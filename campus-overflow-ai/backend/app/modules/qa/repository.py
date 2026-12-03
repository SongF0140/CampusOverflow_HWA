# qa 数据访问：查询与写入函数，仅被本模块 service 调用（架构规则 2.3-3）
# 分层基线 D-2：本文件是模块内唯一允许 import models 的地方；出参一律 schemas。
# 事务约定 D-8：本层只 flush 不 commit，事务边界（commit）在 service 用例层。
from datetime import datetime

from sqlalchemy import and_, desc, func, literal, or_, select, union_all
from sqlalchemy.orm import Session, aliased

from app.modules.qa import domain
from app.modules.qa.models import Answer, Comment, Question, QuestionTag, Tag
from app.modules.qa.schemas import (
    AnswerResponse,
    AnswerUserListItemResponse,
    CommentResponse,
    ModerationContentData,
    PatrolContentItem,
    PublicContentCounts,
    QuestionResponse,
    TagBrief,
    TagResponse,
    VoteTargetData,
)


def get_vote_target(
    db: Session, target_type: str, target_id: int
) -> VoteTargetData | None:
    if target_type == "question":
        row = db.query(
            Question.id, Question.author_id, Question.deleted_at,
            Question.course_id, Question.is_hidden,
        ).filter(Question.id == target_id).first()
    else:
        # 回答只检查自身软删/隐藏；父问题仅提供课程快照，不参与可见性过滤。
        row = db.query(
            Answer.id, Answer.author_id, Answer.deleted_at,
            Question.course_id, Answer.is_hidden,
        ).outerjoin(Question, Question.id == Answer.question_id).filter(
            Answer.id == target_id
        ).first()
    return VoteTargetData(**row._mapping) if row else None


def lock_question(db: Session, question_id: int) -> QuestionResponse | None:
    question = (
        db.query(Question).filter(Question.id == question_id)
        .with_for_update().populate_existing().first()
    )
    return QuestionResponse.model_validate(question) if question else None


def lock_answer_context(
    db: Session, answer_id: int
) -> tuple[QuestionResponse | None, AnswerResponse | None]:
    # 父 id 不可变；定位查询不加锁，实际状态在 Question → Answer 加锁后刷新。
    row = db.query(Answer.question_id).filter(Answer.id == answer_id).first()
    if row is None:
        return None, None
    question = lock_question(db, row[0])
    answer = (
        db.query(Answer).filter(Answer.id == answer_id)
        .with_for_update().populate_existing().first()
    )
    return question, AnswerResponse.model_validate(answer) if answer else None


def lock_vote_target(
    db: Session, target_type: str, target_id: int
) -> VoteTargetData | None:
    if target_type == "question":
        target = lock_question(db, target_id)
        course_id = target.course_id if target else None
    else:
        question, target = lock_answer_context(db, target_id)
        course_id = question.course_id if question else None
    if target is None:
        return None
    return VoteTargetData(
        id=target.id, author_id=target.author_id,
        deleted_at=target.deleted_at, course_id=course_id,
        is_hidden=target.is_hidden,
    )


def adjust_vote_score(db: Session, target_type: str, target_id: int, delta: int) -> None:
    model = Question if target_type == "question" else Answer
    db.query(model).filter(model.id == target_id).update(
        {model.vote_score: model.vote_score + delta}, synchronize_session=False
    )
    db.flush()


def get_vote_score(db: Session, target_type: str, target_id: int) -> int:
    model = Question if target_type == "question" else Answer
    row = db.query(model.vote_score).filter(model.id == target_id).first()
    return row[0] if row else 0


def get_public_content_counts(db: Session, user_id: int) -> PublicContentCounts:
    question_count = db.query(func.count(Question.id)).filter(
        Question.author_id == user_id, Question.deleted_at.is_(None),
        Question.is_hidden.is_(False),
    ).scalar()
    answer_count = db.query(func.count(Answer.id)).filter(
        Answer.author_id == user_id, Answer.deleted_at.is_(None),
        Answer.is_hidden.is_(False),
    ).scalar()
    return PublicContentCounts(
        question_count=question_count or 0, answer_count=answer_count or 0
    )


SORT_LATEST = "latest"
SORT_HOT = "hot"


def get_by_id(db: Session, question_id: int) -> QuestionResponse | None:
    """按主键查询问题（含已软删，可见性由 domain.is_visible 在 service 判定）。"""
    question = db.get(Question, question_id)
    return QuestionResponse.model_validate(question) if question else None


def create_question(
    db: Session, title: str, body: str, course_id: int, author_id: int
) -> QuestionResponse:
    """新建问题，默认 published 状态（标题/正文已由 domain 清洗截断）。"""
    question = Question(title=title, body=body, course_id=course_id, author_id=author_id)
    db.add(question)
    db.flush()
    return QuestionResponse.model_validate(question)


def update_question(
    db: Session, question_id: int, title: str | None, body: str | None
) -> QuestionResponse:
    """编辑问题字段（None 表示不修改）。"""
    question = db.get(Question, question_id)
    if question is None:
        raise domain.QuestionNotFoundError()
    if title is not None:
        question.title = title
    if body is not None:
        question.body = body
    if title is not None or body is not None:
        # 作者已按要求修改，清除治理标记（T-15-E）
        question.needs_revision = False
    db.flush()
    return QuestionResponse.model_validate(question)


def soft_delete(db: Session, question_id: int) -> None:
    """软删除：仅标记 deleted_at，行保留供管理员追溯（E-10）。"""
    question = db.get(Question, question_id, populate_existing=True, with_for_update=True)
    if question is None:
        raise domain.QuestionNotFoundError()
    question.deleted_at = datetime.now()
    db.flush()


def increment_view(db: Session, question_id: int) -> None:
    """浏览数原子自增（详情接口每次 +1）。"""
    db.query(Question).filter(Question.id == question_id).update(
        {Question.view_count: Question.view_count + 1}
    )
    db.flush()


def count_questions_since(db: Session, since: datetime) -> int:
    """指定时间后创建的可见问题数（管理端总览用）。"""
    return int(
        db.query(func.count(Question.id))
        .filter(
            Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Question.created_at >= since,
        )
        .scalar()
        or 0
    )


def list_questions(
    db: Session, page: int, page_size: int, course_id: int | None,
    sort: str, unresolved: bool, keyword: str | None, tag_id: int | None = None,
    created_from: datetime | None = None, created_before: datetime | None = None,
    tag_names: list[str] | None = None,
    author_id: int | None = None,
) -> tuple[list[QuestionResponse], int]:
    """分页列问题：软删不可见（E-10）；支持课程/标签/未解决/关键词筛选与最新/热度排序。

    hot 按投票分降序（T-08 起用 vote_score 快照，替代原浏览数口径）；
    tag_id 筛选经关联表 join（(question_id, tag_id) 唯一约束保证不产生重复行）。
    """
    query = db.query(Question).filter(
        Question.deleted_at.is_(None), Question.is_hidden.is_(False)
    )
    if author_id is not None:
        query = query.filter(Question.author_id == author_id)
    if course_id is not None:
        query = query.filter(Question.course_id == course_id)
    if unresolved:
        query = query.filter(Question.status == domain.STATUS_PUBLISHED)
    if keyword:
        escaped = keyword.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        like = f"%{escaped}%"
        query = query.filter(or_(
            Question.title.like(like, escape="!"), Question.body.like(like, escape="!")
        ))
    if created_from is not None:
        query = query.filter(Question.created_at >= created_from)
    if created_before is not None:
        query = query.filter(Question.created_at < created_before)
    if tag_id is not None:
        query = query.join(QuestionTag, QuestionTag.question_id == Question.id).filter(
            QuestionTag.tag_id == tag_id
        )
    if tag_names:
        tagged_questions = select(QuestionTag.question_id).join(
            Tag, Tag.id == QuestionTag.tag_id
        ).where(Tag.name.in_(tag_names))
        query = query.filter(Question.id.in_(tagged_questions))
    total = query.count()
    if sort == SORT_HOT:
        query = query.order_by(
            Question.vote_score.desc(), Question.created_at.desc(), Question.id.desc()
        )
    else:
        query = query.order_by(Question.created_at.desc(), Question.id.desc())
    offset = (page - 1) * page_size
    questions = query.offset(offset).limit(page_size).all()
    return [QuestionResponse.model_validate(q) for q in questions], total


# ---------- 回答（T-05） ----------

ANSWER_SORT_LATEST = "latest"
ANSWER_SORT_VOTES = "votes"
ANSWER_SORT_ACCEPTED = "accepted"


def get_answer_by_id(db: Session, answer_id: int) -> AnswerResponse | None:
    """按主键查询回答（含已软删，可见性由 domain.is_visible 在 service 判定）。"""
    answer = db.get(Answer, answer_id)
    return AnswerResponse.model_validate(answer) if answer else None


def create_answer(
    db: Session, question_id: int, author_id: int, body: str
) -> AnswerResponse:
    """新建回答（正文已由 domain 清洗截断）。"""
    answer = Answer(question_id=question_id, author_id=author_id, body=body)
    db.add(answer)
    db.flush()
    return AnswerResponse.model_validate(answer)


def update_answer(db: Session, answer_id: int, body: str) -> AnswerResponse:
    """编辑回答正文。"""
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise domain.AnswerNotFoundError()
    answer.body = body
    # 作者已按要求修改，清除治理标记（T-15-E）
    answer.needs_revision = False
    db.flush()
    return AnswerResponse.model_validate(answer)


def soft_delete_answer(db: Session, answer_id: int) -> None:
    """软删除回答：仅标记 deleted_at，行保留供管理员追溯（E-10）。"""
    answer = db.get(Answer, answer_id, populate_existing=True, with_for_update=True)
    if answer is None:
        raise domain.AnswerNotFoundError()
    answer.deleted_at = datetime.now()
    db.flush()


def list_index_snapshot(
    db: Session, cursor: int, limit: int
) -> tuple[list[dict], int | None]:
    """按 id 游标导出可见问题：排除软删与治理隐藏，不返回正文与作者。"""
    rows = (
        db.query(
            Question.id, Question.title, Question.course_id,
            Question.status, Question.updated_at,
        )
        .filter(
            Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Question.id > cursor,
        )
        .order_by(Question.id.asc())
        .limit(limit)
        .all()
    )
    ids = [row.id for row in rows]
    tag_map: dict[int, list[int]] = {}
    if ids:
        for question_id, tag_id in db.query(
            QuestionTag.question_id, QuestionTag.tag_id
        ).filter(QuestionTag.question_id.in_(ids)).all():
            tag_map.setdefault(question_id, []).append(tag_id)
    items = [
        {
            "id": row.id, "title": row.title, "course_id": row.course_id,
            "status": row.status, "tag_ids": tag_map.get(row.id, []),
            "updated_at": row.updated_at,
        }
        for row in rows
    ]
    next_cursor = rows[-1].id if len(rows) == limit else None
    return items, next_cursor


def list_snapshot_by_ids(
    db: Session, ids: list[int], course_id: int | None = None
) -> list[dict]:
    """按 id 复核问答快照候选：只返回当前可见（未软删、未隐藏）的问题。

    Agent 夜间快照只能出候选 id，最终可见性必须回到本查询裁决；
    传入 course_id 时限定课程，避免候选跨课程串用。
    """
    if not ids:
        return []
    query = db.query(
        Question.id, Question.title, Question.course_id,
        Question.status, Question.updated_at,
    ).filter(
        Question.id.in_(ids),
        Question.deleted_at.is_(None),
        Question.is_hidden.is_(False),
    )
    if course_id is not None:
        query = query.filter(Question.course_id == course_id)
    rows = query.all()
    tag_map: dict[int, list[int]] = {}
    row_ids = [row.id for row in rows]
    if row_ids:
        for question_id, tag_id in db.query(
            QuestionTag.question_id, QuestionTag.tag_id
        ).filter(QuestionTag.question_id.in_(row_ids)).all():
            tag_map.setdefault(question_id, []).append(tag_id)
    by_id = {
        row.id: {
            "id": row.id, "title": row.title, "course_id": row.course_id,
            "status": row.status, "tag_ids": tag_map.get(row.id, []),
            "updated_at": row.updated_at,
        }
        for row in rows
    }
    # 按候选顺序回传，去重后保持快照排序；不可见 id 直接丢弃
    seen: set[int] = set()
    items: list[dict] = []
    for candidate_id in ids:
        if candidate_id in seen:
            continue
        seen.add(candidate_id)
        item = by_id.get(candidate_id)
        if item is not None:
            items.append(item)
    return items


def list_answers(
    db: Session, question_id: int, accepted_answer_id: int | None,
    sort: str, page: int, page_size: int,
) -> tuple[list[AnswerResponse], int]:
    """分页列某问题的可见回答（E-10）；accepted 排序将被采纳回答置顶突出展示。

    votes 按投票分降序（T-08 起用 vote_score 快照）。
    """
    query = db.query(Answer).filter(
        Answer.question_id == question_id, Answer.deleted_at.is_(None),
        Answer.is_hidden.is_(False),
    )
    total = query.count()
    if sort == ANSWER_SORT_ACCEPTED and accepted_answer_id is not None:
        query = query.order_by(
            (Answer.id == accepted_answer_id).desc(),
            Answer.created_at.desc(),
            Answer.id.desc(),
        )
    elif sort == ANSWER_SORT_VOTES:
        query = query.order_by(
            Answer.vote_score.desc(), Answer.created_at.desc(), Answer.id.desc()
        )
    else:
        # id 次级排序：时间戳秒级精度下同秒创建保持稳定顺序
        query = query.order_by(Answer.created_at.desc(), Answer.id.desc())
    offset = (page - 1) * page_size
    answers = query.offset(offset).limit(page_size).all()
    return [AnswerResponse.model_validate(a) for a in answers], total


def list_user_answers(
    db: Session, user_id: int, page: int, page_size: int,
) -> tuple[list[AnswerUserListItemResponse], int]:
    query = db.query(Answer, Question.title, Question.accepted_answer_id).join(
        Question, Question.id == Answer.question_id
    ).filter(
        Answer.author_id == user_id, Answer.deleted_at.is_(None),
        Answer.is_hidden.is_(False),
        Question.deleted_at.is_(None), Question.is_hidden.is_(False),
    )
    total = query.count()
    rows = query.order_by(Answer.created_at.desc(), Answer.id.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    items = [
        AnswerUserListItemResponse(
            id=answer.id, question_id=answer.question_id, question_title=title,
            body=answer.body, vote_score=answer.vote_score,
            is_accepted=answer.id == accepted_answer_id,
            recommended_by_assistant=answer.recommended_by_assistant,
            certified_by_teacher=answer.certified_by_teacher,
            certified_by_assistant=answer.certified_by_assistant, created_at=answer.created_at,
        )
        for answer, title, accepted_answer_id in rows
    ]
    return items, total


def count_answers_by_question_ids(db: Session, question_ids: list[int]) -> dict[int, int]:
    """批量统计问题的可见回答数（列表页回填 answer_count，一次 GROUP BY 避免 N+1）。"""
    if not question_ids:
        return {}
    rows = (
        db.query(Answer.question_id, func.count(Answer.id))
        .filter(
            Answer.question_id.in_(question_ids), Answer.deleted_at.is_(None),
            Answer.is_hidden.is_(False),
        )
        .group_by(Answer.question_id)
        .all()
    )
    return {question_id: count for question_id, count in rows}


def count_question_impact(db: Session, question_id: int) -> dict[str, int]:
    """治理 dry-run：统计隐藏/删除问题会波及的回答与评论（只读，不修改状态）。"""
    answer_ids = select(Answer.id).where(
        Answer.question_id == question_id, Answer.deleted_at.is_(None)
    )
    answers = (
        db.query(func.count(Answer.id))
        .filter(Answer.question_id == question_id, Answer.deleted_at.is_(None))
        .scalar()
        or 0
    )
    comments = (
        db.query(func.count(Comment.id))
        .filter(
            Comment.deleted_at.is_(None),
            or_(Comment.question_id == question_id, Comment.answer_id.in_(answer_ids)),
        )
        .scalar()
        or 0
    )
    return {"answers": int(answers), "comments": int(comments), "total": int(answers + comments)}


def count_answer_impact(db: Session, answer_id: int) -> dict[str, int]:
    """治理 dry-run：统计回答下的评论，不修改状态。"""
    comments = (
        db.query(func.count(Comment.id))
        .filter(Comment.answer_id == answer_id, Comment.deleted_at.is_(None))
        .scalar()
        or 0
    )
    return {"comments": int(comments), "total": int(comments)}


def count_comment_impact(db: Session, comment_id: int) -> dict[str, int]:
    """治理 dry-run：顶级评论删除会级联其直接回复。"""
    replies = (
        db.query(func.count(Comment.id))
        .filter(Comment.parent_id == comment_id, Comment.deleted_at.is_(None))
        .scalar()
        or 0
    )
    return {"replies": int(replies), "total": int(replies)}


def count_user_content_impact(db: Session, user_id: int) -> dict[str, int]:
    """治理 dry-run：统计封禁/警告用户时其名下仍有效的内容。"""
    questions = (
        db.query(func.count(Question.id))
        .filter(Question.author_id == user_id, Question.deleted_at.is_(None))
        .scalar()
        or 0
    )
    answers = (
        db.query(func.count(Answer.id))
        .filter(Answer.author_id == user_id, Answer.deleted_at.is_(None))
        .scalar()
        or 0
    )
    comments = (
        db.query(func.count(Comment.id))
        .filter(Comment.author_id == user_id, Comment.deleted_at.is_(None))
        .scalar()
        or 0
    )
    return {
        "questions": int(questions),
        "answers": int(answers),
        "comments": int(comments),
        "total": int(questions + answers + comments),
    }


def accept_answer(db: Session, question_id: int, answer_id: int) -> None:
    """采纳写入：记录被采纳回答并把问题状态迁移为 resolved（US-06）。

    调用方先锁定同题 Question 并校验未采纳，串行化不同回答的采纳竞争（E-05）。
    """
    question = db.get(Question, question_id, populate_existing=True, with_for_update=True)
    if question is None:
        raise domain.QuestionNotFoundError()
    question.accepted_answer_id = answer_id
    question.status = domain.STATUS_RESOLVED
    db.flush()


def unaccept_answer(db: Session, question_id: int) -> None:
    """撤销采纳：清空引用并把问题状态回退为 published（已采纳回答被软删时级联）。"""
    question = db.get(Question, question_id, populate_existing=True, with_for_update=True)
    if question is None:
        raise domain.QuestionNotFoundError()
    question.accepted_answer_id = None
    question.status = domain.STATUS_PUBLISHED
    db.flush()


def set_recommend_flag(db: Session, answer_id: int, recommended: bool) -> None:
    """助教推荐标记写入（E-13：仅展示标记，不改问题状态与采纳权）。"""
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise domain.AnswerNotFoundError()
    answer.recommended_by_assistant = recommended
    db.flush()


def set_certified_flag(
    db: Session, answer_id: int, certified: bool, *, source: str = "teacher",
) -> None:
    """认证来源独立置位，不覆盖另一来源或助教推荐。"""
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise domain.AnswerNotFoundError()
    if source == "assistant":
        answer.certified_by_assistant = certified
    else:
        answer.certified_by_teacher = certified
    db.flush()


# ---------- 评论（T-06） ----------


def get_comment_by_id(db: Session, comment_id: int) -> CommentResponse | None:
    """按主键查询评论（含已软删，可见性由 domain.is_visible 在 service 判定）。"""
    comment = db.get(Comment, comment_id)
    return CommentResponse.model_validate(comment) if comment else None


def create_comment(
    db: Session, body: str, author_id: int,
    question_id: int | None, answer_id: int | None, parent_id: int | None,
) -> CommentResponse:
    """新建评论或二级回复（正文已由 domain 清洗截断）。"""
    comment = Comment(
        body=body,
        author_id=author_id,
        question_id=question_id,
        answer_id=answer_id,
        parent_id=parent_id,
    )
    db.add(comment)
    db.flush()
    return CommentResponse.model_validate(comment)


def soft_delete_comment(db: Session, comment_id: int) -> None:
    """软删除评论：仅标记 deleted_at，行保留供管理员追溯（E-10）。"""
    comment = db.get(Comment, comment_id)
    if comment is None:
        raise domain.CommentNotFoundError()
    comment.deleted_at = datetime.now()
    db.flush()


def soft_delete_replies(db: Session, parent_id: int) -> None:
    """级联软删某顶级评论的全部直接回复（顶级评论被删时避免回复孤儿化）。"""
    db.query(Comment).filter(
        Comment.parent_id == parent_id, Comment.deleted_at.is_(None)
    ).update({Comment.deleted_at: datetime.now()}, synchronize_session=False)
    db.flush()


def list_top_comments(
    db: Session, question_id: int | None, answer_id: int | None, page: int, page_size: int
) -> tuple[list[CommentResponse], int]:
    """分页列某目标的顶级评论（软删不可见 E-10），按创建时间正序（对话时序）。"""
    query = db.query(Comment).filter(
        Comment.deleted_at.is_(None), Comment.is_hidden.is_(False),
        Comment.parent_id.is_(None),
    )
    if question_id is not None:
        query = query.filter(Comment.question_id == question_id)
    else:
        query = query.filter(Comment.answer_id == answer_id)
    total = query.count()
    offset = (page - 1) * page_size
    comments = (
        query.order_by(Comment.created_at.asc(), Comment.id.asc())
        .offset(offset)
        .limit(page_size)
        .all()
    )
    return [CommentResponse.model_validate(c) for c in comments], total


def list_replies_by_parent_ids(
    db: Session, parent_ids: list[int]
) -> list[CommentResponse]:
    """批量取一批顶级评论的可见回复（避免 N+1），按创建时间正序。"""
    if not parent_ids:
        return []
    replies = (
        db.query(Comment)
        .filter(
            Comment.parent_id.in_(parent_ids), Comment.deleted_at.is_(None),
            Comment.is_hidden.is_(False),
        )
        .order_by(Comment.created_at.asc(), Comment.id.asc())
        .all()
    )
    return [CommentResponse.model_validate(c) for c in replies]


# ---------- 标签（T-07） ----------


def get_tag_by_id(db: Session, tag_id: int) -> TagBrief | None:
    """按主键查询标签（供 service 校验请求体引用的标签存在性；出参 schema，D-2）。"""
    tag = db.get(Tag, tag_id)
    return TagBrief(id=tag.id, name=tag.name, type=tag.type) if tag else None


def get_tag_detail(db: Session, tag_id: int) -> TagResponse | None:
    row = (
        db.query(Tag, func.count(Question.id))
        .outerjoin(QuestionTag, QuestionTag.tag_id == Tag.id)
        .outerjoin(
            Question,
            (Question.id == QuestionTag.question_id) & Question.deleted_at.is_(None)
            & Question.is_hidden.is_(False),
        )
        .filter(Tag.id == tag_id).group_by(Tag.id).first()
    )
    if row is None:
        return None
    tag, count = row
    return TagResponse(id=tag.id, name=tag.name, type=tag.type, question_count=count)


def get_tag_by_name(db: Session, name: str) -> TagBrief | None:
    """按名称精确查询标签（内联自定义标签同名复用，名称全局唯一）。"""
    tag = db.query(Tag).filter(Tag.name == name).first()
    return TagBrief(id=tag.id, name=tag.name, type=tag.type) if tag else None


def create_tag(db: Session, name: str, tag_type: str) -> TagBrief:
    """新建标签（名称已由 domain 清洗截断；类型为 domain 常量）。"""
    tag = Tag(name=name, type=tag_type)
    db.add(tag)
    db.flush()
    return TagBrief(id=tag.id, name=tag.name, type=tag.type)


def get_bound_tag_ids(db: Session, question_id: int) -> list[int]:
    """查询问题已绑定的标签 id（E-03 判重与上限计算用）。"""
    rows = db.query(QuestionTag.tag_id).filter(QuestionTag.question_id == question_id).all()
    return [tag_id for (tag_id,) in rows]


def bind_tags(db: Session, question_id: int, tag_ids: list[int]) -> None:
    """写入问题-标签绑定行（并发竞争由 uq_question_tags_pair 唯一约束兜底，E-03）。"""
    for tag_id in tag_ids:
        db.add(QuestionTag(question_id=question_id, tag_id=tag_id))
    db.flush()


def get_tags_by_question_ids(
    db: Session, question_ids: list[int]
) -> dict[int, list[TagBrief]]:
    """批量取一批问题的标签（列表/详情回填 tags，一次查询避免 N+1），按绑定时间正序。"""
    if not question_ids:
        return {}
    rows = (
        db.query(QuestionTag.question_id, Tag)
        .join(Tag, Tag.id == QuestionTag.tag_id)
        .filter(QuestionTag.question_id.in_(question_ids))
        .order_by(QuestionTag.created_at.asc(), Tag.id.asc())
        .all()
    )
    result: dict[int, list[TagBrief]] = {}
    for question_id, tag in rows:
        result.setdefault(question_id, []).append(
            TagBrief(id=tag.id, name=tag.name, type=tag.type)
        )
    return result


def list_tags(db: Session, keyword: str | None, hot: bool) -> list[TagResponse]:
    """标签列表：question_count 只统计未软删问题（E-10，双重 outerjoin 保持零绑定标签）。

    hot=true 按绑定数降序取前 HOT_TAGS_LIMIT 个，且只含有绑定的标签（热门语义）。
    """
    query = (
        db.query(Tag, func.count(Question.id))
        .outerjoin(QuestionTag, QuestionTag.tag_id == Tag.id)
        .outerjoin(
            Question,
            (Question.id == QuestionTag.question_id) & Question.deleted_at.is_(None)
            & Question.is_hidden.is_(False),
        )
        .group_by(Tag.id)
    )
    if keyword:
        query = query.filter(Tag.name.like(f"%{keyword}%"))
    if hot:
        query = query.having(func.count(Question.id) > 0).order_by(
            func.count(Question.id).desc(), Tag.id.asc()
        ).limit(domain.HOT_TAGS_LIMIT)
    else:
        query = query.order_by(Tag.id.asc())
    return [
        TagResponse(id=tag.id, name=tag.name, type=tag.type, question_count=count)
        for tag, count in query.all()
    ]


def list_related_questions(db: Session, question_id: int) -> list[QuestionResponse]:
    source = aliased(QuestionTag)
    shared = (
        db.query(QuestionTag.question_id, func.count().label("shared_count"))
        .join(source, source.tag_id == QuestionTag.tag_id)
        .filter(source.question_id == question_id, QuestionTag.question_id != question_id)
        .group_by(QuestionTag.question_id).subquery()
    )
    rows = (
        db.query(Question).join(shared, shared.c.question_id == Question.id)
        .filter(Question.deleted_at.is_(None), Question.is_hidden.is_(False))
        .order_by(shared.c.shared_count.desc(), Question.vote_score.desc(),
                  Question.created_at.desc(), Question.id.desc()).limit(10).all()
    )
    return [QuestionResponse.model_validate(row) for row in rows]


def count_questions_by_course_ids(db: Session, course_ids: list[int]) -> dict[int, int]:
    if not course_ids:
        return {}
    return dict(db.query(Question.course_id, func.count(Question.id)).filter(
        Question.course_id.in_(course_ids), Question.deleted_at.is_(None),
        Question.is_hidden.is_(False),
    ).group_by(Question.course_id).all())


def list_questions_for_sync(
    db: Session,
    updated_after: datetime,
    cursor_id: int,
    limit: int,
) -> list[Question]:
    """增量同步（T-17 N-05）：按更新时间过滤、id 游标升序，排除软删/隐藏。"""
    return (
        db.query(Question)
        .filter(
            Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Question.updated_at >= updated_after,
            Question.id > cursor_id,
        )
        .order_by(Question.id.asc())
        .limit(limit)
        .all()
    )


def list_recent_questions(
    db: Session,
    course_id: int,
    created_from: datetime,
    limit: int,
    *,
    created_before: datetime | None = None,
) -> list[QuestionResponse]:
    """课程近期可见问题（KN-R02 周报分析）：软删/隐藏排除，创建时间倒序。

    只读查询，不更新浏览量；正文与标签由 service 组装给内部接口。
    """
    rows = (
        db.query(Question)
        .filter(
            Question.course_id == course_id,
            Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Question.created_at >= created_from,
        )
    )
    if created_before is not None:
        rows = rows.filter(Question.created_at < created_before)
    ordered = rows.order_by(Question.created_at.desc(), Question.id.desc()).limit(limit).all()
    return [QuestionResponse.model_validate(row) for row in ordered]


def list_course_tags(db: Session, course_id: int) -> list[TagResponse]:
    count = func.count(Question.id)
    rows = db.query(Tag, count).join(QuestionTag, QuestionTag.tag_id == Tag.id).join(
        Question, Question.id == QuestionTag.question_id
    ).filter(
        Question.course_id == course_id, Question.deleted_at.is_(None),
        Question.is_hidden.is_(False),
    ).group_by(
        Tag.id
    ).order_by(count.desc(), Tag.id.asc()).limit(10).all()
    return [TagResponse(id=tag.id, name=tag.name, type=tag.type, question_count=n)
            for tag, n in rows]


def list_course_activity_batch(
    db: Session, course_id: int, last_count: int | None, last_user_id: int | None,
) -> list[tuple[int, int]]:
    questions = select(Question.author_id.label("user_id")).where(
        Question.course_id == course_id, Question.deleted_at.is_(None),
        Question.is_hidden.is_(False),
    )
    answers = select(Answer.author_id.label("user_id")).join(
        Question, Question.id == Answer.question_id
    ).where(Question.course_id == course_id, Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Answer.deleted_at.is_(None), Answer.is_hidden.is_(False))
    activity = union_all(questions, answers).subquery()
    counts = select(activity.c.user_id, func.count().label("activity_count")).group_by(
        activity.c.user_id
    ).subquery()
    query = db.query(counts.c.user_id, counts.c.activity_count)
    if last_count is not None and last_user_id is not None:
        query = query.filter(or_(counts.c.activity_count < last_count, and_(
            counts.c.activity_count == last_count, counts.c.user_id > last_user_id
        )))
    return [(uid, n) for uid, n in query.order_by(
        counts.c.activity_count.desc(), counts.c.user_id.asc()
    ).limit(100).all()]


# ---------- 治理处置（US-14，governance 模块专用：绕过用户鉴权，只 flush 不 commit） ----------
#
# 与作者自删（soft_delete*）的区别：不经用户鉴权、不自行 commit，
# 工单留痕与内容处置由 governance service 在同一事务内提交，失败整体回滚。

_MOD_MODELS = {"question": Question, "answer": Answer, "comment": Comment}

#获取治理目标ORM行
def moderation_get_target(
    db: Session, target_type: str, target_id: int, *, for_update: bool = False,
) -> Question | Answer | Comment | None:
    """探针取治理目标 ORM 行（含已软删/已隐藏，状态由调用方判定）。"""
    model = _MOD_MODELS.get(target_type)
    if model is None:
        return None
    query = db.query(model).filter(model.id == target_id)
    if for_update:
        query = query.with_for_update().populate_existing()
    return query.first()

# 正文与可见性在同一查询中读取，避免只检查目标自身而泄漏不可见父级的下属内容。
def moderation_get_content(
    db: Session, target_type: str, target_id: int
) -> ModerationContentData | None:
    """读取目标及父级均可见的正文与课程；不执行处置或浏览量更新。"""
    if target_type == "question":
        row = db.query(
            Question.id, Question.author_id, Question.course_id,
            Question.title, Question.body,
        ).filter(
            Question.id == target_id, Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
        ).first()
        if row is None:
            return None
        return ModerationContentData(
            target_type=target_type, target_id=row.id, author_id=row.author_id,
            course_id=row.course_id, title=row.title, body=row.body,
        )
    if target_type == "answer":
        row = db.query(
            Answer.id, Answer.author_id, Answer.body, Question.course_id, Question.title,
        ).join(Question, Answer.question_id == Question.id).filter(
            Answer.id == target_id, Answer.deleted_at.is_(None), Answer.is_hidden.is_(False),
            Question.deleted_at.is_(None), Question.is_hidden.is_(False),
        ).first()
        if row is None:
            return None
        return ModerationContentData(
            target_type=target_type, target_id=row.id, author_id=row.author_id,
            course_id=row.course_id, title=row.title, body=row.body,
        )
    if target_type == "comment":
        return _visible_comment_content(db, target_id)
    return None


def _visible_comment_content(db: Session, target_id: int) -> ModerationContentData | None:
    parent = aliased(Comment)
    row = db.query(
        Comment.id, Comment.author_id, Comment.body, Question.course_id, Question.title,
    ).outerjoin(Answer, Comment.answer_id == Answer.id).join(
        Question, or_(Comment.question_id == Question.id, Answer.question_id == Question.id),
    ).outerjoin(parent, Comment.parent_id == parent.id).filter(
        Comment.id == target_id, Comment.deleted_at.is_(None), Comment.is_hidden.is_(False),
        Question.deleted_at.is_(None), Question.is_hidden.is_(False),
        or_(Comment.answer_id.is_(None), and_(
            Answer.id.is_not(None), Answer.deleted_at.is_(None), Answer.is_hidden.is_(False),
        )),
        or_(Comment.parent_id.is_(None), and_(
            parent.id.is_not(None), parent.deleted_at.is_(None), parent.is_hidden.is_(False),
        )),
    ).first()
    if row is None:
        return None
    return ModerationContentData(
        target_type="comment", target_id=row.id, author_id=row.author_id,
        course_id=row.course_id, title=row.title, body=row.body,
    )


#临时隐藏治理目标
def moderation_set_hidden(db: Session, target_type: str, target_id: int) -> None:
    """临时隐藏：置 is_hidden，行保留、可恢复（US-14）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None:
        raise domain.QuestionNotFoundError()
    row.is_hidden = True
    db.flush()

#软删除治理目标
def moderation_set_deleted(db: Session, target_type: str, target_id: int) -> None:
    """软删除：置 deleted_at，行保留供追溯（US-14/E-10）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None:
        raise domain.QuestionNotFoundError()
    row.deleted_at = datetime.now()
    db.flush()


#恢复治理目标可见（申诉撤销 hide 处置，T-15-A）
def moderation_restore_visible(db: Session, target_type: str, target_id: int) -> None:
    """恢复可见：清除 is_hidden（申诉复核撤销隐藏处置）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None:
        raise domain.QuestionNotFoundError()
    row.is_hidden = False
    db.flush()


#恢复软删除治理目标（申诉撤销 delete 处置，T-15-A）
def moderation_restore_deleted(db: Session, target_type: str, target_id: int) -> None:
    """恢复软删内容：清除 deleted_at（申诉复核撤销删除处置）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None:
        raise domain.QuestionNotFoundError()
    row.deleted_at = None
    db.flush()


# 要求修改（T-15-E）：置位不改变可见性，作者编辑后自动清除
def moderation_set_needs_revision(db: Session, target_type: str, target_id: int) -> None:
    """置 needs_revision（仅问题/回答支持，评论无编辑流程）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None or not hasattr(row, "needs_revision"):
        raise domain.ModerationTargetUnavailableError()
    row.needs_revision = True
    db.flush()


def moderation_clear_needs_revision(db: Session, target_type: str, target_id: int) -> None:
    """清除 needs_revision（申诉复核撤销 edit 处置，T-15-E）。"""
    model = _MOD_MODELS[target_type]
    row = db.query(model).filter(model.id == target_id).with_for_update(
    ).populate_existing().first()
    if row is None or not hasattr(row, "needs_revision"):
        raise domain.ModerationTargetUnavailableError()
    row.needs_revision = False
    db.flush()


#全站新内容巡检清单（US-13 静默检测，T-15-B）
def list_patrol_contents(
    db: Session,
    created_from: datetime | None,
    limit: int,
    *,
    after_type: str | None = None,
    after_id: int | None = None,
    target_types: list[str] | None = None,
) -> list[PatrolContentItem]:
    """全站时间窗内新内容（问题/回答/评论合并）：软删/隐藏排除，作者与课程归属随行。

    回答的课程经父问题推导；评论课程经父问题/父回答的问题推导（一次查询内 join）。
    供 Agent 静默巡检调度器读取；只读、不更新浏览量、不含隐私字段。
    """
    # 评论两路课程归属需要两个独立的 Question 别名（父问题 / 父回答的问题）
    patrol_question = aliased(Question)
    patrol_question_via_answer = aliased(Question)
    rows = (
        db.query(
            literal("question").label("target_type"),
            Question.id.label("target_id"),
            Question.body.label("body"),
            Question.author_id.label("author_id"),
            Question.course_id.label("course_id"),
        )
        .filter(
            Question.deleted_at.is_(None),
            Question.is_hidden.is_(False),
            Question.created_at >= created_from if created_from else literal(True),
        )
        .union_all(
            db.query(
                literal("answer"),
                Answer.id,
                Answer.body,
                Answer.author_id,
                Question.course_id,
            )
            .join(Question, Question.id == Answer.question_id)
            .filter(
                Answer.deleted_at.is_(None),
                Answer.is_hidden.is_(False),
                Question.deleted_at.is_(None),
                Question.is_hidden.is_(False),
                Answer.created_at >= created_from if created_from else literal(True),
            ),
            db.query(
                literal("comment"),
                Comment.id,
                Comment.body,
                Comment.author_id,
                func.coalesce(patrol_question.course_id, patrol_question_via_answer.course_id),
            )
            .join(
                patrol_question,
                patrol_question.id == Comment.question_id,
                isouter=True,
            )
            .join(
                Answer,
                Answer.id == Comment.answer_id,
                isouter=True,
            )
            .join(
                patrol_question_via_answer,
                patrol_question_via_answer.id == Answer.question_id,
                isouter=True,
            )
            .filter(
                Comment.deleted_at.is_(None),
                Comment.is_hidden.is_(False),
                Comment.created_at >= created_from if created_from else literal(True),
            ),
        )
    )
    if created_from is None:
        candidates = rows.subquery()
        rows = db.query(candidates)
        if target_types:
            rows = rows.filter(candidates.c.target_type.in_(target_types))
        if after_type is not None and after_id is not None:
            rows = rows.filter(
                or_(
                    candidates.c.target_type > after_type,
                    and_(candidates.c.target_type == after_type, candidates.c.target_id > after_id),
                )
            )
        rows = rows.order_by("target_type", "target_id").limit(limit).all()
    else:
        rows = rows.order_by(desc("target_id")).limit(limit).all()
    return [
        PatrolContentItem(
            target_type=row.target_type,
            target_id=row.target_id,
            body=row.body,
            author_id=row.author_id,
            course_id=row.course_id,
        )
        for row in rows
    ]

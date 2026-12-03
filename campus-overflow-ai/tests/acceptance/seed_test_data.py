"""向已迁移的隔离 MySQL 追加可重复使用的前后端验收数据。"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

sys.path.insert(0, str(Path(__file__).parents[2] / "backend"))

from app.core.security import hash_password
from app.modules.courses.models import (
    Course,
    CourseAssistant,
    CourseKnowledgeNode,
    CourseMember,
    TeacherWeeklyReport,
    TeachingPlanItem,
)
from app.modules.governance.models import Appeal, ModerationCase
from app.modules.identity.models import User
from app.modules.interaction.models import Notification, QuestionVote, ReputationLog
from app.modules.qa.models import Answer, Comment, Question, QuestionTag, Tag


MARKER = "[ACCEPTANCE-SEED]"
PASSWORD = os.environ.get("ACCEPTANCE_TEST_PASSWORD", "")
QUESTION_COUNT = 1000
OUTPUT = Path(__file__).with_name("test-accounts.json")


def require_test_database() -> str:
    raw_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not raw_url:
        raise SystemExit("请通过 TEST_DATABASE_URL 显式指定隔离测试 MySQL。")
    url = make_url(raw_url)
    db_name = (url.database or "").lower()
    host = (url.host or "").lower()
    if not db_name or "test" not in db_name:
        raise SystemExit("目标数据库名必须包含 test；拒绝连接。")
    if url.get_backend_name() != "mysql":
        raise SystemExit("种子脚本只允许 MySQL 测试数据库。")
    if host in {"", "0.0.0.0", "::"}:
        raise SystemExit("必须显式指定测试数据库主机；拒绝连接。")
    return raw_url


def get_or_create_user(
    db: Session,
    *,
    username: str,
    role: str,
    identity_type: str = "undergraduate",
    status: str = "active",
    password_hash: str,
) -> User:
    email = f"{username}@acceptance.test.invalid"
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            username=username,
            email=email,
            password_hash=password_hash,
            role=role,
            status=status,
            ban_reason="验收用例：测试封禁账号" if status == "banned" else None,
            identity_type=identity_type,
            reputation_score=0,
            bio=f"{MARKER} 自动化验收账号",
        )
        db.add(user)
        db.flush()
    return user


def get_or_create_course(db: Session, teacher: User, ordinal: int) -> Course:
    code = f"ACC-TEST-{ordinal:02d}"
    course = db.scalar(select(Course).where(Course.code == code))
    if course is None:
        course = Course(
            name=f"{MARKER} 验收课程 {ordinal:02d}",
            code=code,
            description=f"{MARKER} 课程权限、搜索与分页测试数据",
            semester="2026-FALL",
            teacher_id=teacher.id,
        )
        db.add(course)
        db.flush()
    return course


def ensure_course_assistant(
    db: Session, course_id: int, user_id: int, status: str,
    reviewed_by: int | None = None,
) -> None:
    """按 R-005 写入课程级助教关系；重复执行保持幂等。"""
    relation = db.scalar(
        select(CourseAssistant).where(
            CourseAssistant.course_id == course_id,
            CourseAssistant.user_id == user_id,
        )
    )
    if relation is None:
        relation = CourseAssistant(course_id=course_id, user_id=user_id, status=status)
        db.add(relation)
    else:
        relation.status = status
    relation.reviewed_by = reviewed_by
    relation.reviewed_at = (
        datetime.now(UTC).replace(tzinfo=None) if reviewed_by is not None else None
    )


def ensure_member(db: Session, course_id: int, user_id: int) -> None:
    exists = db.scalar(
        select(CourseMember.id).where(
            CourseMember.course_id == course_id,
            CourseMember.user_id == user_id,
        )
    )
    if exists is None:
        db.add(CourseMember(course_id=course_id, user_id=user_id))


def seed(db: Session) -> dict[str, object]:
    password_hash = hash_password(PASSWORD)
    users: dict[str, User] = {}
    user_specs = [
        ("admin", "admin", "undergraduate", "active"),
        ("teacher_a", "teacher", "undergraduate", "active"),
        ("teacher_b", "teacher", "undergraduate", "active"),
        ("student_a", "student", "undergraduate", "active"),
        ("student_b", "student", "undergraduate", "active"),
        ("student_c", "student", "undergraduate", "active"),
        ("student_d", "student", "undergraduate", "active"),
        ("student_e", "student", "undergraduate", "active"),
        ("student_f", "student", "undergraduate", "active"),
        ("student_g", "student", "undergraduate", "active"),
        ("student_h", "student", "undergraduate", "active"),
        ("assistant_pending", "student", "postgraduate", "active"),
        ("assistant_approved", "student", "postgraduate", "active"),
        ("student_banned", "student", "undergraduate", "banned"),
    ]
    for name, role, identity, status in user_specs:
        users[name] = get_or_create_user(
            db,
            username=f"acceptance_{name}",
            role=role,
            identity_type=identity,
            status=status,
            password_hash=password_hash,
        )
    db.flush()

    courses = [
        get_or_create_course(db, users["teacher_a"], 1),
        get_or_create_course(db, users["teacher_a"], 2),
        get_or_create_course(db, users["teacher_b"], 3),
    ]
    for course in courses:
        for name in ("student_a", "student_b", "student_c", "student_d", "assistant_pending", "assistant_approved"):
            ensure_member(db, course.id, users[name].id)
        ensure_course_assistant(
            db, course.id, users["assistant_approved"].id, "approved",
            reviewed_by=course.teacher_id,
        )
    ensure_course_assistant(
        db, courses[1].id, users["assistant_pending"].id, "pending"
    )
    db.flush()

    tag_names = ["算法", "数据结构", "数据库", "网络", "操作系统", "[ACCEPTANCE-SEED] 自定义标签"]
    tags: list[Tag] = []
    for index, name in enumerate(tag_names):
        tag = db.scalar(select(Tag).where(Tag.name == name))
        if tag is None:
            tag = Tag(name=name, type="tech" if index < 5 else "custom")
            db.add(tag)
            db.flush()
        tags.append(tag)

    nodes = db.scalars(
        select(CourseKnowledgeNode).where(CourseKnowledgeNode.course_id == courses[0].id)
    ).all()
    if not nodes:
        db.add_all(
            [
                CourseKnowledgeNode(
                    course_id=courses[0].id,
                    name=name,
                    sort_key=name,
                    parent_id=None,
                    position=None,
                    source="teacher",
                    created_by=users["teacher_a"].id,
                )
                for name in ("基础概念", "排序算法", "图论")
            ]
        )
        db.flush()
        nodes = db.scalars(
            select(CourseKnowledgeNode).where(
                CourseKnowledgeNode.course_id == courses[0].id
            )
        ).all()
    if not db.scalar(
        select(TeachingPlanItem.id).where(TeachingPlanItem.title == f"{MARKER} 教学计划条目")
    ):
        db.add(
            TeachingPlanItem(
                course_id=courses[0].id,
                teacher_id=users["teacher_a"].id,
                title=f"{MARKER} 教学计划条目",
                detail="用于教师端计划新增、编辑、删除验收。",
                source="manual",
                status="open",
            )
        )
    report = db.scalar(
        select(TeacherWeeklyReport).where(
            TeacherWeeklyReport.agent_run_id == f"{MARKER}-weekly-report"
        )
    )
    if report is None:
        report_date = now_date = datetime.now(UTC).date()
        report = TeacherWeeklyReport(
            course_id=courses[0].id,
            teacher_id=users["teacher_a"].id,
            week_start=report_date - timedelta(days=6),
            week_end=report_date,
            content=f"{MARKER} 周报内容",
            uncovered_topics=[],
            heatmap=[],
            question_count=12,
            agent_run_id=f"{MARKER}-weekly-report",
        )
        db.add(report)
        db.flush()
    graph_node = next((node for node in nodes if node.name == "图论"), nodes[0])
    report.uncovered_topics = [
        {"topic": "图论", "question_count": 3, "suggestion": "补充图遍历相关讲解"}
    ]
    report.heatmap = [
        {"node_id": graph_node.id, "node_name": graph_node.name, "question_count": 3}
    ]

    existing = {
        row.title: row
        for row in db.scalars(
            select(Question).where(Question.title.like(f"{MARKER} Q-%"))
        ).all()
    }
    questions: list[Question] = []
    question_tag_pairs: list[tuple[Question, Tag]] = []
    student_names = [f"student_{letter}" for letter in "abcdefgh"]
    now = datetime.now(UTC).replace(tzinfo=None)
    for index in range(QUESTION_COUNT):
        title = f"{MARKER} Q-{index:04d} 并发与功能验收问题"
        question = existing.get(title)
        if question is None:
            course = courses[index % len(courses)]
            author = users[student_names[index % len(student_names)]]
            question = Question(
                title=title,
                body=(
                    f"{MARKER} 合成问题 {index:04d}。用于分页、搜索、详情、课程权限和 100 并发验收。"
                ),
                course_id=course.id,
                author_id=author.id,
                status="published",
                view_count=index % 25,
                vote_score=0,
                is_hidden=False,
                needs_revision=False,
                created_at=now - timedelta(minutes=index),
            )
            db.add(question)
            existing[title] = question
        questions.append(question)
        if index < 60:
            question_tag_pairs.append((question, tags[index % len(tags)]))
    db.flush()
    for question, tag in question_tag_pairs:
        if not db.scalar(
            select(QuestionTag.question_id).where(
                QuestionTag.question_id == question.id,
                QuestionTag.tag_id == tag.id,
            )
        ):
            db.add(QuestionTag(question_id=question.id, tag_id=tag.id))

    answer_map: dict[int, Answer] = {}
    for index, question in enumerate(questions[:20]):
        answer = db.scalar(select(Answer).where(Answer.body == f"{MARKER} 回答 {index:02d}"))
        if answer is None:
            answer = Answer(
                body=f"{MARKER} 回答 {index:02d}",
                question_id=question.id,
                author_id=users["student_b" if index % 2 == 0 else "student_c"].id,
            )
            db.add(answer)
        answer_map[question.id] = answer
    db.flush()

    if not db.scalar(select(Comment.id).where(Comment.body == f"{MARKER} 問題頂層評論")):
        top_comment = Comment(
            body=f"{MARKER} 問題頂層評論",
            question_id=questions[0].id,
            author_id=users["student_b"].id,
        )
        db.add(top_comment)
        db.flush()
        db.add(
            Comment(
                body=f"{MARKER} 問題二級回覆",
                question_id=questions[0].id,
                author_id=users["student_c"].id,
                parent_id=top_comment.id,
            )
        )
    if not db.scalar(select(Comment.id).where(Comment.body == f"{MARKER} 回答評論")):
        db.add(
            Comment(
                body=f"{MARKER} 回答評論",
                answer_id=answer_map[questions[0].id].id,
                author_id=users["student_d"].id,
            )
        )

    vote_exists = db.scalar(
        select(QuestionVote.id).where(
            QuestionVote.question_id == questions[0].id,
            QuestionVote.user_id == users["student_d"].id,
        )
    )
    if vote_exists is None:
        db.add(
            QuestionVote(
                question_id=questions[0].id,
                user_id=users["student_d"].id,
                value=1,
            )
        )
        questions[0].vote_score += 1
        author = users["student_a"]
        author.reputation_score += 5
        db.add(
            ReputationLog(
                user_id=author.id,
                delta=5,
                reason="question_upvoted",
                ref_type="question",
                ref_id=questions[0].id,
                course_id=questions[0].course_id,
            )
        )

    notification = db.scalar(
        select(Notification.id).where(Notification.title == f"{MARKER} 未读通知")
    )
    if notification is None:
        db.add(
            Notification(
                recipient_id=users["student_a"].id,
                type="answered",
                title=f"{MARKER} 未读通知",
                link=f"/questions/{questions[0].id}",
                is_read=False,
            )
        )
        db.add(
            Notification(
                recipient_id=users["student_a"].id,
                type="answered",
                title=f"{MARKER} 已读通知",
                link=f"/questions/{questions[1].id}",
                is_read=True,
            )
        )

    case = db.scalar(
        select(ModerationCase).where(ModerationCase.reason == f"{MARKER} 待审核工单")
    )
    if case is None:
        case = ModerationCase(
            target_type="question",
            target_id=questions[2].id,
            risk_level="mid",
            source="admin",
            reason=f"{MARKER} 待审核工单",
            snapshot=json.dumps({"title": questions[2].title}, ensure_ascii=False),
            status="pending",
        )
        db.add(case)
        db.flush()
    if not db.scalar(select(Appeal.id).where(Appeal.reason == f"{MARKER} 待處理申訴")):
        db.add(
            Appeal(
                case_id=case.id,
                user_id=users["student_a"].id,
                reason=f"{MARKER} 待處理申訴",
                status="pending",
            )
        )

    db.commit()
    return {
        "database": "configured test database",
        "users": len(users),
        "courses": len(courses),
        "questions": len(questions),
        "answers": len(answer_map),
        "password": PASSWORD,
        "accounts": {
            name: {
                "username": user.username,
                "email": user.email,
                "role": user.role,
                "status": user.status,
                "assistant_course_ids": (
                    [course.id for course in courses]
                    if name == "assistant_approved" else []
                ),
                "user_id": user.id,
            }
            for name, user in users.items()
        },
        "course_ids": [course.id for course in courses],
        "sample_question_ids": [question.id for question in questions[:20]],
        "marker": MARKER,
    }


def main() -> None:
    raw_url = require_test_database()
    engine = create_engine(raw_url, pool_pre_ping=True, pool_recycle=1800)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        with factory() as db:
            result = seed(db)
        OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({key: value for key, value in result.items() if key != "accounts"}, ensure_ascii=False))
        print(f"测试账号清单已写入：{OUTPUT}")
    except Exception:
        with factory() as db:
            db.rollback()
        raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()

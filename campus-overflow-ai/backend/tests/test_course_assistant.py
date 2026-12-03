"""R-005：课程级助教关系的申请、审核、范围与能力校验。"""

import logging
import secrets

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.modules.courses import repository as course_repository
from app.modules.courses.models import Course, CourseAssistant
from app.modules.identity.models import User
from app.modules.qa.models import Answer, Question

PASSWORD = secrets.token_urlsafe(12)


def _user(
    db: Session, name: str, role: str = "student", identity_type: str = "undergraduate",
) -> User:
    user = User(
        username=name, email=f"{name}@example.com",
        password_hash=hash_password(PASSWORD), role=role, identity_type=identity_type,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _course(db: Session, code: str, teacher_id: int) -> Course:
    course = Course(name=f"课程{code}", code=code, teacher_id=teacher_id)
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


def _answer_in(db: Session, course: Course, author_id: int) -> Answer:
    question = Question(course_id=course.id, author_id=author_id, title="问题", body="正文")
    db.add(question)
    db.flush()
    answer = Answer(question_id=question.id, author_id=author_id, body="回答")
    db.add(answer)
    db.commit()
    db.refresh(answer)
    return answer


def _apply(client: TestClient, student: User, course: Course):
    return client.post(
        f"/api/courses/{course.id}/assistant-applications", headers=_auth(student)
    )


def _review(
    client: TestClient, reviewer: User, course: Course, target: User, action: str,
    comment: str | None = None,
):
    payload: dict[str, str] = {"action": action}
    if comment is not None:
        payload["comment"] = comment
    return client.post(
        f"/api/courses/{course.id}/assistant-applications/{target.id}/review",
        json=payload,
        headers=_auth(reviewer),
    )


def test_apply_creates_pending_and_declares_postgraduate(
    client: TestClient, db_session: Session,
) -> None:
    teacher = _user(db_session, "ca_t1", role="teacher")
    student = _user(db_session, "ca_s1")
    course = _course(db_session, "CA1", teacher.id)

    response = _apply(client, student, course)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "pending"
    db_session.expire_all()
    assert db_session.get(User, student.id).identity_type == "postgraduate"
    relation = db_session.query(CourseAssistant).filter_by(
        course_id=course.id, user_id=student.id
    ).one()
    assert relation.status == "pending"


def test_duplicate_pending_application_rejected(
    client: TestClient, db_session: Session,
) -> None:
    teacher = _user(db_session, "ca_t2", role="teacher")
    student = _user(db_session, "ca_s2")
    course = _course(db_session, "CA2", teacher.id)

    assert _apply(client, student, course).status_code == 200
    assert _apply(client, student, course).status_code == 400


def test_reject_allows_reapply(client: TestClient, db_session: Session) -> None:
    teacher = _user(db_session, "ca_t3", role="teacher")
    student = _user(db_session, "ca_s3")
    course = _course(db_session, "CA3", teacher.id)

    _apply(client, student, course)
    rejected = _review(client, teacher, course, student, "reject")
    assert rejected.status_code == 200
    assert rejected.json()["data"]["status"] == "rejected"

    reapplied = _apply(client, student, course)
    assert reapplied.status_code == 200
    assert reapplied.json()["data"]["status"] == "pending"


def test_review_comment_is_not_logged_verbatim(
    client: TestClient, db_session: Session, caplog,
) -> None:
    teacher = _user(db_session, "ca_t_log", role="teacher")
    student = _user(db_session, "ca_s_log")
    course = _course(db_session, "CA_LOG", teacher.id)
    _apply(client, student, course)
    caplog.set_level(logging.INFO)
    comment = "联系电话 13800138000，请线下处理"
    response = _review(client, teacher, course, student, "reject", comment)
    assert response.status_code == 200
    assert comment not in caplog.text
    assert "13800138000" not in caplog.text
    assert "comment_present=True" in caplog.text


def test_teacher_can_only_review_own_course(
    client: TestClient, db_session: Session,
) -> None:
    owner = _user(db_session, "ca_owner", role="teacher")
    other = _user(db_session, "ca_other", role="teacher")
    student = _user(db_session, "ca_s4")
    course = _course(db_session, "CA4", owner.id)

    _apply(client, student, course)
    assert _review(client, other, course, student, "approve").status_code == 403
    assert _review(client, owner, course, student, "approve").status_code == 200


def test_admin_can_review_any_course(client: TestClient, db_session: Session) -> None:
    teacher = _user(db_session, "ca_t5", role="teacher")
    admin = _user(db_session, "ca_admin", role="admin")
    student = _user(db_session, "ca_s5")
    course = _course(db_session, "CA5", teacher.id)

    _apply(client, student, course)
    assert _review(client, admin, course, student, "approve").status_code == 200


def test_inbox_is_scoped_to_teacher_courses(client: TestClient, db_session: Session) -> None:
    teacher_a = _user(db_session, "ca_ta", role="teacher")
    teacher_b = _user(db_session, "ca_tb", role="teacher")
    admin = _user(db_session, "ca_admin2", role="admin")
    student = _user(db_session, "ca_s6")
    course_a = _course(db_session, "CA6A", teacher_a.id)
    course_b = _course(db_session, "CA6B", teacher_b.id)
    _apply(client, student, course_a)
    _apply(client, student, course_b)

    mine = client.get("/api/courses/assistant-applications/inbox", headers=_auth(teacher_a))
    assert mine.status_code == 200
    assert [item["course_id"] for item in mine.json()["data"]["items"]] == [course_a.id]

    all_items = client.get("/api/courses/assistant-applications/inbox", headers=_auth(admin))
    assert all_items.status_code == 200
    assert {item["course_id"] for item in all_items.json()["data"]["items"]} == {
        course_a.id, course_b.id
    }


def test_assistant_capability_is_limited_to_approved_course(
    client: TestClient, db_session: Session,
) -> None:
    teacher = _user(db_session, "ca_t7", role="teacher")
    assistant = _user(db_session, "ca_asg", identity_type="postgraduate")
    course_a = _course(db_session, "CA7A", teacher.id)
    course_b = _course(db_session, "CA7B", teacher.id)
    student = _user(db_session, "ca_answer_author")
    answer_a = _answer_in(db_session, course_a, student.id)
    answer_b = _answer_in(db_session, course_b, student.id)
    db_session.add(CourseAssistant(course_id=course_a.id, user_id=assistant.id, status="approved"))
    db_session.commit()

    assert client.post(
        f"/api/answers/{answer_a.id}/recommend", json={"recommended": True},
        headers=_auth(assistant),
    ).status_code == 200
    assert client.post(
        f"/api/answers/{answer_b.id}/recommend", json={"recommended": True},
        headers=_auth(assistant),
    ).status_code == 403

    assert client.post(
        f"/api/answers/{answer_a.id}/certify", headers=_auth(assistant)
    ).status_code == 200
    assert client.post(
        f"/api/answers/{answer_b.id}/certify", headers=_auth(assistant)
    ).status_code == 403


def test_rejected_relation_does_not_grant_capability(
    client: TestClient, db_session: Session,
) -> None:
    teacher = _user(db_session, "ca_t8", role="teacher")
    assistant = _user(db_session, "ca_asg2", identity_type="postgraduate")
    course = _course(db_session, "CA8", teacher.id)
    answer = _answer_in(db_session, course, _user(db_session, "ca_answer_author2").id)
    db_session.add(CourseAssistant(course_id=course.id, user_id=assistant.id, status="rejected"))
    db_session.commit()

    assert client.post(
        f"/api/answers/{answer.id}/certify", headers=_auth(assistant)
    ).status_code == 403


def test_mine_lists_applications_with_course_name(
    client: TestClient, db_session: Session,
) -> None:
    teacher = _user(db_session, "ca_t9", role="teacher")
    student = _user(db_session, "ca_s9")
    course = _course(db_session, "CA9", teacher.id)
    _apply(client, student, course)

    response = client.get("/api/courses/assistant-applications/mine", headers=_auth(student))

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [(item["course_id"], item["status"]) for item in items] == [(course.id, "pending")]
    assert items[0]["course_name"] == course.name


def test_non_student_cannot_apply(client: TestClient, db_session: Session) -> None:
    teacher = _user(db_session, "ca_t10", role="teacher")
    course = _course(db_session, "CA10", teacher.id)
    assert _apply(client, teacher, course).status_code == 403


def test_application_unique_race_is_converted_to_business_error(
    client: TestClient, db_session: Session, monkeypatch,
) -> None:
    """并发首次申请的唯一键冲突不能变成 500；回滚后按已有 pending 返回 400。"""
    teacher = _user(db_session, "ca_t11", role="teacher")
    student = _user(db_session, "ca_s11")
    course = _course(db_session, "CA11", teacher.id)
    db_session.add(CourseAssistant(
        course_id=course.id, user_id=student.id, status="pending",
    ))
    db_session.commit()

    real_get = course_repository.get_assistant_relation
    calls = {"count": 0}

    def race_get(db: Session, course_id: int, user_id: int):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return real_get(db, course_id, user_id)

    def fail_insert(*_args, **_kwargs):
        raise IntegrityError(
            "INSERT INTO course_assistants", {}, Exception("duplicate unique key"),
        )

    monkeypatch.setattr(course_repository, "get_assistant_relation", race_get)
    monkeypatch.setattr(course_repository, "upsert_assistant_application", fail_insert)

    response = _apply(client, student, course)

    assert response.status_code == 400
    assert "待审核" in response.json()["message"]


def test_course_list_assistant_scope_filters_by_current_user(
    client: TestClient, db_session: Session,
) -> None:
    """approved/available 由服务端筛选并计算 total，不依赖全站第一页。"""
    teacher = _user(db_session, "ca_t12", role="teacher")
    student = _user(db_session, "ca_s12")
    course_pending = _course(db_session, "CA12A", teacher.id)
    course_approved = _course(db_session, "CA12B", teacher.id)
    course_rejected = _course(db_session, "CA12C", teacher.id)
    db_session.add_all([
        CourseAssistant(course_id=course_pending.id, user_id=student.id, status="pending"),
        CourseAssistant(course_id=course_approved.id, user_id=student.id, status="approved"),
        CourseAssistant(course_id=course_rejected.id, user_id=student.id, status="rejected"),
    ])
    db_session.commit()
    headers = _auth(student)

    approved = client.get(
        "/api/courses", params={"assistant_scope": "approved", "page_size": 100},
        headers=headers,
    )
    assert approved.status_code == 200
    assert [item["id"] for item in approved.json()["data"]["items"]] == [course_approved.id]
    assert approved.json()["data"]["total"] == 1

    available = client.get(
        "/api/courses", params={"assistant_scope": "available", "page_size": 100},
        headers=headers,
    )
    assert available.status_code == 200
    assert [item["id"] for item in available.json()["data"]["items"]] == [course_rejected.id]
    assert available.json()["data"]["total"] == 1

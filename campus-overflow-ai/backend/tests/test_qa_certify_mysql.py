"""教师认证真实 MySQL 持久化验证；仅在已迁移的独立测试库执行。"""
import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.modules.courses.models import Course
from app.modules.identity.models import User
from app.modules.qa import service as qa_service
from app.modules.qa.models import Answer, Question


@pytest.fixture
def mysql_cert_case():
    raw_url = os.environ.get("TEST_MYSQL_DATABASE_URL")
    if not raw_url:
        pytest.skip("未配置 TEST_MYSQL_DATABASE_URL；SQLite 不能提供 MySQL 隔离证据")
    url = make_url(raw_url)
    if url.get_backend_name() != "mysql" or "test" not in (url.database or "").lower():
        pytest.fail("专用测试 URL 必须指向库名含 test 的 MySQL 数据库", pytrace=False)
    engine = create_engine(url, pool_size=2, max_overflow=0)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    token = "cert_" + uuid4().hex
    user_ids = []
    course_id = question_id = answer_id = None
    try:
        with sessions() as db:
            teacher = User(username=f"{token}_t", email=f"{token}_t@example.com",
                           password_hash="unused", role="teacher")
            student = User(username=f"{token}_s", email=f"{token}_s@example.com",
                           password_hash="unused", role="student")
            db.add_all([teacher, student])
            db.flush()
            user_ids = [teacher.id, student.id]
            course = Course(name="认证测试", code=token, teacher_id=teacher.id)
            db.add(course)
            db.flush()
            course_id = course.id
            question = Question(title="认证测试", body="测试", course_id=course_id,
                                author_id=student.id)
            db.add(question)
            db.flush()
            question_id = question.id
            answer = Answer(body="学生回答", question_id=question_id, author_id=student.id)
            db.add(answer)
            db.flush()
            answer_id = answer.id
            db.commit()
        yield engine, sessions, user_ids[0], answer_id
    finally:
        if answer_id is not None:
            with sessions() as db:
                db.query(Question).filter(Question.id == question_id).update(
                    {Question.accepted_answer_id: None}, synchronize_session=False
                )
                db.query(Answer).filter(Answer.id == answer_id).delete(synchronize_session=False)
                db.query(Question).filter(Question.id == question_id).delete(
                    synchronize_session=False
                )
                db.query(Course).filter(Course.id == course_id).delete(synchronize_session=False)
                db.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
                db.commit()
        engine.dispose()


def _certified_flag(engine, answer_id: int) -> int:
    """独立连接查询，避免复用 Session 的 identity map 或旧事务。"""
    with engine.connect() as connection:
        value = connection.execute(
            text("SELECT certified_by_teacher FROM answers WHERE id = :id"),
            {"id": answer_id},
        ).scalar_one()
    return int(value)


def test_certify_commit_then_fresh_connection_reads_true(mysql_cert_case):
    engine, sessions, teacher_id, answer_id = mysql_cert_case
    with sessions() as db:
        result = qa_service.certify_answer(db, teacher_id, answer_id, True)

    assert result == {"answer_id": answer_id, "certified_by_teacher": True}
    assert _certified_flag(engine, answer_id) == 1


def test_duplicate_certify_is_idempotent(mysql_cert_case):
    engine, sessions, teacher_id, answer_id = mysql_cert_case
    with sessions() as db:
        qa_service.certify_answer(db, teacher_id, answer_id, True)
    with sessions() as db:
        result = qa_service.certify_answer(db, teacher_id, answer_id, True)

    assert result["certified_by_teacher"] is True
    assert _certified_flag(engine, answer_id) == 1


def test_uncertify_persists_false(mysql_cert_case):
    engine, sessions, teacher_id, answer_id = mysql_cert_case
    with sessions() as db:
        qa_service.certify_answer(db, teacher_id, answer_id, True)
    with sessions() as db:
        result = qa_service.certify_answer(db, teacher_id, answer_id, False)

    assert result == {"answer_id": answer_id, "certified_by_teacher": False}
    assert _certified_flag(engine, answer_id) == 0

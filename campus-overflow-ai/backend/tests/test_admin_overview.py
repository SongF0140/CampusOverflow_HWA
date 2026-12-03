# 管理端总览聚合接口：5 个计数一次返回，短 TTL 缓存减少重复查询。
import secrets
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.governance.models import Appeal, ModerationCase
from app.modules.governance.service_admin import overview_cache
from app.modules.identity.models import User
from app.modules.qa.models import Question

TEST_PASSWORD = secrets.token_urlsafe(12)
URL = "/api/governance/overview"


def _user(db: Session, username: str, role: str = "student") -> User:
    user = User(
        username=username, email=f"{username}@example.com",
        password_hash=TEST_PASSWORD, role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _case(db: Session, status: str = "pending", source: str = "agent") -> ModerationCase:
    case = ModerationCase(
        target_type="question", target_id=1, risk_level="high", source=source,
        reason="总览计数", snapshot="{}", status=status,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


@pytest.fixture
def admin(db_session: Session) -> User:
    return _user(db_session, "overview_admin", "admin")


def test_overview_requires_admin_and_returns_all_counts(
    client: TestClient, db_session: Session, admin: User
) -> None:
    student = _user(db_session, "overview_student")
    _user(db_session, "overview_teacher", "teacher")
    question = Question(
        title="今日问题", body="正文", course_id=1, author_id=student.id,
        created_at=datetime.now(),
    )
    db_session.add(question)
    db_session.commit()
    _case(db_session)
    _case(db_session, status="agent_proposed")
    executed = _case(db_session, status="executed")
    db_session.add(Appeal(
        case_id=executed.id, user_id=student.id, reason="申诉", status="pending",
    ))
    db_session.commit()

    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=_auth(student)).status_code == 403

    resp = client.get(URL, headers=_auth(admin))
    assert resp.status_code == 200
    assert resp.json()["data"] == {
        "users": 3,
        "today_questions": 1,
        "pending_cases": 1,
        "agent_proposed_cases": 1,
        "pending_appeals": 1,
    }


def test_overview_cache_hits_until_cleared(
    client: TestClient, db_session: Session, admin: User
) -> None:
    overview_cache.clear()
    _case(db_session)
    headers = _auth(admin)

    first = client.get(URL, headers=headers).json()["data"]["pending_cases"]
    assert first == 1
    _case(db_session)
    # 命中缓存：数据变化在 TTL 内不立即反映
    assert client.get(URL, headers=headers).json()["data"]["pending_cases"] == 1

    overview_cache.clear()
    assert client.get(URL, headers=headers).json()["data"]["pending_cases"] == 2

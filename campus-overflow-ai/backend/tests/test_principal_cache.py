# principal 短 TTL 缓存：命中减少查库，写路径必须显式失效，避免封禁/角色变更滞后。
import secrets

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.principal_cache import invalidate_principal
from app.core.security import create_access_token
from app.modules.identity.models import User

TEST_PASSWORD = secrets.token_urlsafe(12)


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


def test_principal_cache_hit_and_explicit_invalidation(
    client: TestClient, db_session: Session
) -> None:
    student = _user(db_session, "cache_student")
    headers = _auth(student)
    url = "/api/governance/overview"

    assert client.get(url, headers=headers).status_code == 403

    # 绕过服务直接改库：缓存仍返回旧 principal，权限不变
    student.role = "admin"
    db_session.commit()
    assert client.get(url, headers=headers).status_code == 403

    invalidate_principal(student.id)
    assert client.get(url, headers=headers).status_code == 200


def test_ban_user_invalidates_cached_principal(
    client: TestClient, db_session: Session
) -> None:
    student = _user(db_session, "cache_banned")
    admin = _user(db_session, "cache_admin", "admin")
    headers = _auth(student)
    me_url = "/api/users/me"

    # 先请求一次，确保 principal 已进缓存
    assert client.get(me_url, headers=headers).status_code == 200

    resp = client.post(
        f"/api/users/{student.id}/ban",
        json={"reason": "缓存失效测试"},
        headers=_auth(admin),
    )
    assert resp.status_code == 200

    assert client.get(me_url, headers=headers).status_code == 403

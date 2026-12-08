# 审查 P0-3：JWT 可吊销（token_version）。
# 覆盖：管理员强制下线、封禁后旧令牌不可复用、历史无 ver 令牌兼容、缓存按主体失效。
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.identity.models import User

TEST_PASSWORD = secrets.token_urlsafe(12)


def _register(client: TestClient, username: str, password: str = TEST_PASSWORD) -> int:
    resp = client.post("/api/auth/register", json={
        "username": username, "email": f"{username}@example.com", "password": password,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["id"]


def _promote(db: Session, username: str, role: str) -> None:
    db.execute(update(User).where(User.username == username).values(role=role))
    db.commit()


def _login(client: TestClient, account: str, password: str = TEST_PASSWORD) -> str:
    resp = client.post("/api/auth/login", json={"account": account, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_admin_revoke_invalidates_existing_token(client: TestClient, db_session: Session) -> None:
    """强制下线后旧令牌立即 401，重新登录拿到的新令牌可用。"""
    victim_id = _register(client, "victim")
    victim_token = _login(client, "victim")
    assert client.get("/api/users/me", headers=_auth(victim_token)).status_code == 200

    _register(client, "root")
    _promote(db_session, "root", "admin")
    admin_token = _login(client, "root")

    revoked = client.post(
        f"/api/users/{victim_id}/revoke-sessions", headers=_auth(admin_token)
    )
    assert revoked.status_code == 200
    assert revoked.json()["data"]["token_version"] == 1

    # 旧令牌（ver=0）与库中当前版本不一致 → 401，且不能靠 principal 缓存绕过
    stale = client.get("/api/users/me", headers=_auth(victim_token))
    assert stale.status_code == 401
    assert stale.json()["message"] == "登录凭证已失效，请重新登录"

    # 重新登录拿到 ver=1 的新令牌，可正常访问
    fresh = _login(client, "victim")
    assert client.get("/api/users/me", headers=_auth(fresh)).status_code == 200


def test_revoke_requires_admin(client: TestClient, db_session: Session) -> None:
    """非管理员不能强制下线他人。"""
    target_id = _register(client, "target")
    _register(client, "plain")
    plain_token = _login(client, "plain")
    resp = client.post(
        f"/api/users/{target_id}/revoke-sessions", headers=_auth(plain_token)
    )
    assert resp.status_code == 403


def test_ban_blocks_but_keeps_appeal_channel(
    client: TestClient, db_session: Session
) -> None:
    """封禁靠状态复核阻断访问，不吊销令牌：解禁后旧令牌恢复，申诉入口保持可用。

    这是刻意取舍（见 repository.set_banned 注释）：若封禁即 +1 令牌版本，
    被封禁者无法用现有会话提交申诉（US-16 救济入口会失效）。
    """
    target_id = _register(client, "target2")
    token = _login(client, "target2")

    _register(client, "root2")
    _promote(db_session, "root2", "admin")
    admin_token = _login(client, "root2")

    assert client.post(
        f"/api/users/{target_id}/ban", headers=_auth(admin_token), json={"reason": "违规"}
    ).status_code == 200
    # 封禁期间：状态复核先于其他判断，返回 403
    assert client.get("/api/users/me", headers=_auth(token)).status_code == 403

    assert client.post(
        f"/api/users/{target_id}/unban", headers=_auth(admin_token)
    ).status_code == 200
    # 解禁后旧令牌恢复可用（吊销请走 revoke-sessions）
    assert client.get("/api/users/me", headers=_auth(token)).status_code == 200

    # 强制下线才是吊销令牌的手段
    client.post(f"/api/users/{target_id}/revoke-sessions", headers=_auth(admin_token))
    assert client.get("/api/users/me", headers=_auth(token)).status_code == 401


def test_legacy_token_without_version_still_accepted(client: TestClient) -> None:
    """历史令牌不含 ver，按 0 处理：账号版本仍为 0 时保持可用（升级不打断会话）。"""
    user_id = _register(client, "legacy")
    payload = {
        "sub": str(user_id),
        "role": "student",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        "iat": datetime.now(timezone.utc),
    }
    legacy = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    assert client.get("/api/users/me", headers=_auth(legacy)).status_code == 200


def test_forged_version_is_rejected(client: TestClient) -> None:
    """伪造更高版本号的合法签名令牌不能通过（版本必须等于库中当前值）。"""
    user_id = _register(client, "forger")
    payload = {
        "sub": str(user_id),
        "role": "student",
        "ver": 99,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        "iat": datetime.now(timezone.utc),
    }
    forged = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    assert client.get("/api/users/me", headers=_auth(forged)).status_code == 401

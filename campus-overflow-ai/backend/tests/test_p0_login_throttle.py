# 审查 P0-4：登录失败限流（账号维度必开，IP 维度需反代透传 X-Forwarded-For）。
# 用可注入时钟推进窗口，不 sleep；断言锁定、清零、维度开关与"不落原始账号"。
import secrets
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity import throttle
from app.modules.identity.models import LoginThrottle

TEST_PASSWORD = secrets.token_urlsafe(12)
GOOD = datetime(2026, 1, 1, 12, 0, 0)


class _Clock:
    now = GOOD


def _register(client: TestClient, username: str, password: str = TEST_PASSWORD) -> int:
    resp = client.post("/api/auth/register", json={
        "username": username, "email": f"{username}@example.com", "password": password,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["id"]


def _login(client: TestClient, account: str, password: str):
    return client.post("/api/auth/login", json={"account": account, "password": password})


def test_account_locked_after_max_failures(client: TestClient, monkeypatch) -> None:
    """连续失败达到阈值后，即使密码正确也返回 429；窗口/锁定期过后恢复。"""
    _Clock.now = GOOD
    monkeypatch.setattr(throttle, "_now", lambda: _Clock.now)
    _register(client, "lockme")

    for _ in range(5):
        assert _login(client, "lockme", "wrong-password").status_code == 401

    locked = _login(client, "lockme", TEST_PASSWORD)
    assert locked.status_code == 429
    assert locked.json()["code"] == 429
    assert "登录失败次数过多" in locked.json()["message"]

    # 锁定期结束后（窗口同步过期）自动恢复
    _Clock.now = GOOD.replace(hour=13)
    assert _login(client, "lockme", TEST_PASSWORD).status_code == 200


def test_success_resets_failure_counter(client: TestClient, monkeypatch) -> None:
    """中途登录成功会清零，不会累计到锁定。"""
    _Clock.now = GOOD
    monkeypatch.setattr(throttle, "_now", lambda: _Clock.now)
    _register(client, "resetme")

    for _ in range(4):
        assert _login(client, "resetme", "wrong").status_code == 401
    assert _login(client, "resetme", TEST_PASSWORD).status_code == 200
    for _ in range(4):
        assert _login(client, "resetme", "wrong").status_code == 401
    # 若未清零，此处 8 次失败必然已锁定
    assert _login(client, "resetme", TEST_PASSWORD).status_code == 200


def test_throttle_stores_only_hashes(client: TestClient, db_session: Session) -> None:
    """计数表只存 sha256 主体哈希，不落账号原文。"""
    _register(client, "hashme")
    assert _login(client, "hashme", "wrong").status_code == 401

    rows = db_session.query(LoginThrottle).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.scope == "account"
    assert len(row.key_hash) == 64
    assert "hashme" not in row.key_hash


def test_ip_dimension_disabled_by_default(client: TestClient, db_session: Session) -> None:
    """未开启 IP 维度时，即使透传 X-Forwarded-For 也只记账号维度一行。"""
    _register(client, "ipless")
    for _ in range(2):
        resp = client.post(
            "/api/auth/login",
            json={"account": "ipless", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert resp.status_code == 401
    rows = db_session.query(LoginThrottle).all()
    assert {row.scope for row in rows} == {"account"}


def test_throttle_can_be_disabled(client: TestClient, monkeypatch) -> None:
    """开关关闭时不做限流（仅用于排障/压测，需显式配置）。"""
    monkeypatch.setattr(throttle.settings, "login_throttle_enabled", False)
    _register(client, "free")
    for _ in range(8):
        assert _login(client, "free", "wrong").status_code == 401
    assert _login(client, "free", TEST_PASSWORD).status_code == 200

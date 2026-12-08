# 审查 P0-1：服务间凭证读写分权。
# 读 token 只放行安全方法；写 token 放行全部；未配置分权时回退旧单一 token。
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings

READ_TOKEN = "r" * 48
WRITE_TOKEN = "w" * 48

RUN_BODY = {"task_type": "moderation_scan", "input_summary": "巡检扫描"}


@pytest.fixture
def split_tokens(monkeypatch):
    """开启读写分权（生产态由 config 门禁强制配置）。"""
    monkeypatch.setattr(settings, "agent_read_token", READ_TOKEN)
    monkeypatch.setattr(settings, "agent_write_token", WRITE_TOKEN)


def test_read_token_cannot_write(client: TestClient, split_tokens) -> None:
    """读 token 可用于只读内部接口，但不能建运行记录。"""
    read_headers = {"X-Service-Token": READ_TOKEN}
    assert client.get("/internal/agent/runtime-config", headers=read_headers).status_code == 200
    blocked = client.post("/internal/agent/runs", headers=read_headers, json=RUN_BODY)
    assert blocked.status_code == 401
    assert blocked.json()["message"] == "服务间凭证缺失或无效"


def test_read_token_cannot_advance_decision(client: TestClient, split_tokens) -> None:
    """工单决策是写操作：读 token 不足以推进（需写 token 或管理员 JWT）。"""
    resp = client.patch(
        "/internal/agent/moderation-cases/1/decision",
        headers={"X-Service-Token": READ_TOKEN},
        json={"manager_feedback": "读 token 尝试推进", "decision": "skip"},
    )
    assert resp.status_code == 401


def test_write_token_covers_read_and_write(client: TestClient, split_tokens) -> None:
    write_headers = {"X-Service-Token": WRITE_TOKEN}
    assert client.get(
        "/internal/agent/runtime-config", headers=write_headers
    ).status_code == 200
    assert client.post(
        "/internal/agent/runs", headers=write_headers, json=RUN_BODY
    ).status_code == 200


def test_unknown_token_rejected_in_both_directions(client: TestClient, split_tokens) -> None:
    other = {"X-Service-Token": "x" * 48}
    assert client.get("/internal/agent/runtime-config", headers=other).status_code == 401
    assert client.post("/internal/agent/runs", headers=other, json=RUN_BODY).status_code == 401


def test_legacy_single_token_still_works_when_unconfigured(client: TestClient) -> None:
    """未配置分权（本地默认）时，旧单一 token 行为不变。"""
    legacy = {"X-Service-Token": settings.agent_service_token}
    assert client.get("/internal/agent/runtime-config", headers=legacy).status_code == 200
    assert client.post("/internal/agent/runs", headers=legacy, json=RUN_BODY).status_code == 200

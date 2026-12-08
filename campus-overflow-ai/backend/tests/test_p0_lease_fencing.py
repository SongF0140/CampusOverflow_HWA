# 审查 P0-2：租约 fencing 落到写路径 + 跨实例容量单一真源。
# 覆盖：容量未配置拒绝、请求容量不再采信、有效租约放行、被接管/过期/释放后 409、
# 强制模式要求写请求携带租约、非内部路径不受影响。
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.modules.governance.models import AgentSlotLease

SERVICE = {"X-Service-Token": settings.agent_service_token}


@pytest.fixture(autouse=True)
def _lease_config(monkeypatch):
    """默认启用治理/问答容量；强制模式默认关闭（与生产默认一致）。"""
    monkeypatch.setattr(settings, "agent_lease_capacity_governance", 1)
    monkeypatch.setattr(settings, "agent_lease_capacity_qa", 1)
    monkeypatch.setattr(settings, "agent_lease_required", False)


def _claim(client: TestClient, **overrides) -> dict:
    payload = {
        "kind": "governance", "capacity": 1, "job_id": "job-lease",
        "instance_id": "agent-a", "ttl_seconds": 60,
    }
    payload.update(overrides)
    resp = client.post("/internal/agent/slot-leases/claim", headers=SERVICE, json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _lease_headers(lease: dict, token: str | None = None) -> dict:
    return {
        **SERVICE,
        "X-Lease-Kind": lease["kind"],
        "X-Lease-No": str(lease["slot_no"]),
        "X-Lease-Token": token if token is not None else lease["fencing_token"],
    }


def _create_run(client: TestClient, headers: dict) -> object:
    return client.post(
        "/internal/agent/runs",
        headers=headers,
        json={"task_type": "moderation_scan", "input_summary": "巡检扫描"},
    )


def test_claim_rejected_when_server_capacity_missing(
    client: TestClient, monkeypatch,
) -> None:
    """容量未在服务端配置时直接拒绝，不回退到调用方声明的容量。"""
    monkeypatch.setattr(settings, "agent_lease_capacity_governance", 0)
    resp = client.post("/internal/agent/slot-leases/claim", headers=SERVICE, json={
        "kind": "governance", "capacity": 8, "job_id": "job-x",
        "instance_id": "agent-a", "ttl_seconds": 60,
    })
    assert resp.status_code == 409
    assert resp.json()["message"].startswith("governance 槽位跨实例容量未配置")


def test_request_capacity_is_ignored(client: TestClient) -> None:
    """请求声明 64，服务端容量为 1：第二个任务仍然只能拿到 409。"""
    _claim(client, capacity=64, job_id="job-a")
    resp = client.post("/internal/agent/slot-leases/claim", headers=SERVICE, json={
        "kind": "governance", "capacity": 64, "job_id": "job-b",
        "instance_id": "agent-b", "ttl_seconds": 60,
    })
    assert resp.status_code == 409
    assert resp.json()["message"] == "全局槽位已满"


def test_write_allowed_with_valid_lease(client: TestClient) -> None:
    lease = _claim(client)
    assert _create_run(client, _lease_headers(lease)).status_code == 200


def test_write_rejected_after_takeover(client: TestClient, db_session) -> None:
    """租约被其他实例接管后，旧 fencing_token 的写请求 409（核心修复点）。"""
    lease = _claim(client)
    row = db_session.query(AgentSlotLease).filter_by(
        kind=lease["kind"], slot_no=lease["slot_no"],
    ).one()
    row.fencing_token = "f" * 64
    db_session.commit()

    stale = _create_run(client, _lease_headers(lease))
    assert stale.status_code == 409
    assert stale.json()["message"] == "租约已被其他实例接管，停止写入"


def test_write_rejected_after_release(client: TestClient) -> None:
    lease = _claim(client)
    client.post(
        f"/internal/agent/slot-leases/{lease['kind']}/{lease['slot_no']}/release",
        headers=SERVICE, json={"fencing_token": lease["fencing_token"]},
    )
    stale = _create_run(client, _lease_headers(lease))
    assert stale.status_code == 409
    assert "已失效或被释放" in stale.json()["message"]


def test_write_rejected_after_expiry(client: TestClient, db_session) -> None:
    lease = _claim(client)
    row = db_session.query(AgentSlotLease).filter_by(
        kind=lease["kind"], slot_no=lease["slot_no"],
    ).one()
    row.lease_expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    db_session.commit()

    stale = _create_run(client, _lease_headers(lease))
    assert stale.status_code == 409
    assert stale.json()["message"].startswith("租约已过期")


def test_incomplete_lease_headers_rejected(client: TestClient) -> None:
    lease = _claim(client)
    headers = {**SERVICE, "X-Lease-Kind": lease["kind"], "X-Lease-No": str(lease["slot_no"])}
    resp = _create_run(client, headers)
    assert resp.status_code == 409
    assert "不完整" in resp.json()["message"]


def test_required_mode_blocks_writes_without_lease(
    client: TestClient, monkeypatch,
) -> None:
    """强制模式下写请求必须携带租约；读请求保持可用，便于排障。"""
    monkeypatch.setattr(settings, "agent_lease_required", True)

    blocked = _create_run(client, SERVICE)
    assert blocked.status_code == 409
    assert "缺少租约标识" in blocked.json()["message"]

    # 读接口不强制：运行池配置读取仍可访问
    readable = client.get("/internal/agent/runtime-config", headers=SERVICE)
    assert readable.status_code == 200

    lease = _claim(client)
    assert _create_run(client, _lease_headers(lease)).status_code == 200


def test_guard_skips_non_internal_paths(client: TestClient, monkeypatch) -> None:
    """守卫只作用于 /internal/agent，公开接口与登录流程不受影响。"""
    monkeypatch.setattr(settings, "agent_lease_required", True)
    assert client.get("/api/health").status_code == 200
    assert client.get("/health").status_code == 200

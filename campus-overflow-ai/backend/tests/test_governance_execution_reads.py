# 审批读取走普通查询，只有过期关闭才加行锁；避免读请求抢占写锁。
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.modules.governance import service_executions


def _patch_common(monkeypatch) -> None:
    monkeypatch.setattr(service_executions, "_admin", lambda *args, **kwargs: None)
    monkeypatch.setattr(service_executions, "_public", lambda item: "ok")


def test_read_request_does_not_lock_row(monkeypatch) -> None:
    calls: list[bool] = []
    item = SimpleNamespace(
        status="pending",
        expires_at=datetime.now() + timedelta(days=1),
    )

    def fake_get(db, request_id, *, case_id=None, for_update=False):
        calls.append(for_update)
        return item

    monkeypatch.setattr(service_executions.repository, "get_governance_approval", fake_get)
    _patch_common(monkeypatch)

    assert service_executions.read_request(None, 1, "request-1") == "ok"
    assert calls == [False]


def test_expired_read_locks_only_when_closing(monkeypatch) -> None:
    calls: list[bool] = []
    expired = SimpleNamespace(
        status="pending",
        expires_at=datetime.now() - timedelta(days=1),
    )

    def fake_get(db, request_id, *, case_id=None, for_update=False):
        calls.append(for_update)
        return expired

    closed: dict = {}

    def fake_close(db, request_id, status, approved_by, note):
        closed.update({"status": status, "approved_by": approved_by, "note": note})
        return SimpleNamespace(status="expired")

    monkeypatch.setattr(service_executions.repository, "get_governance_approval", fake_get)
    monkeypatch.setattr(
        service_executions.repository, "close_governance_approval", fake_close
    )
    _patch_common(monkeypatch)
    db = SimpleNamespace(commit=lambda: None)

    assert service_executions.read_request(db, 1, "request-1") == "ok"
    assert calls == [False, True]
    assert closed == {"status": "expired", "approved_by": None, "note": "等待已过期"}

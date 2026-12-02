# T-22D：成功运行生成待发布 skill 提案（SK-R01/SK-R02）。
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.governance import repository_skill
from app.modules.governance.models import WorkflowSkill, WorkflowSkillVersion

AUTH = {"X-Service-Token": settings.agent_service_token}
PROPOSALS_URL = "/internal/agent/skills/proposals"


def _body(**patch) -> dict:
    body = {
        "name": "moderation_scan 成功路径 · run-12345678",
        "task_type": "moderation_scan",
        "course_id": 7,
        "source_run_id": "run-12345678",
        "content": {
            "conditions": ["任务类型：moderation_scan", "课程 ID：7"],
            "steps": ["s1：调用 fetchModerationTarget", "s2：调用 proposeGovernance"],
            "tips": ["执行前仍按当前目标复核版本"],
            "checks": ["仍须通过当前工具白名单与人工审批"],
            "max_tokens": 1500,
        },
    }
    body.update(patch)
    return body


def test_skill_proposal_requires_service_token(client: TestClient) -> None:
    assert client.post(PROPOSALS_URL, json=_body()).status_code == 401


def test_skill_proposal_creates_unpublished_draft_idempotently(
    client: TestClient, db_session: Session, caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="app.action"):
        first = client.post(PROPOSALS_URL, headers=AUTH, json=_body())
    assert first.status_code == 200, first.text
    skill = first.json()["data"]
    assert skill["status"] == "draft"
    assert skill["current_version"] is None
    assert skill["created_by"] is None

    version = db_session.execute(
        select(WorkflowSkillVersion).where(
            WorkflowSkillVersion.source_run_id == "run-12345678"
        )
    ).scalar_one()
    assert version.status == "draft"
    assert version.created_by is None
    assert version.content["steps"] == [
        "s1：调用 fetchModerationTarget",
        "s2：调用 proposeGovernance",
    ]

    second = client.post(PROPOSALS_URL, headers=AUTH, json=_body())
    assert second.status_code == 200
    assert second.json()["data"]["id"] == skill["id"]
    assert db_session.execute(
        select(func.count()).select_from(WorkflowSkill)
    ).scalar_one() == 1

    injectable = client.get(
        "/internal/agent/skills",
        params={"task_type": "moderation_scan", "course_id": 7},
        headers=AUTH,
    ).json()["data"]["items"]
    assert injectable == []
    assert "skill action=proposal" in caplog.text


def test_skill_proposal_insert_race_returns_existing_draft(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = client.post(PROPOSALS_URL, headers=AUTH, json=_body())
    assert first.status_code == 200, first.text
    existing_id = first.json()["data"]["id"]

    original = repository_skill.get_skill_by_source_run_id
    misses = {"remaining": 1}

    def miss_precheck_once(db, source_run_id):
        if misses["remaining"]:
            misses["remaining"] -= 1
            return None
        return original(db, source_run_id)

    monkeypatch.setattr(
        repository_skill, "get_skill_by_source_run_id", miss_precheck_once
    )
    raced = client.post(PROPOSALS_URL, headers=AUTH, json=_body())

    assert raced.status_code == 200, raced.text
    assert raced.json()["data"]["id"] == existing_id
    assert db_session.execute(
        select(func.count()).select_from(WorkflowSkill)
    ).scalar_one() == 1


def test_skill_proposal_rejects_sensitive_text(
    client: TestClient, db_session: Session,
) -> None:
    response = client.post(
        PROPOSALS_URL,
        headers=AUTH,
        json=_body(
            content={
                "conditions": [],
                "steps": ["password=super-secret"],
                "tips": [],
                "checks": [],
                "max_tokens": 1500,
            }
        ),
    )
    assert response.status_code == 400
    assert response.json()["message"] == "skill 提案包含敏感信息，已拒绝"
    assert db_session.execute(
        select(func.count()).select_from(WorkflowSkill)
    ).scalar_one() == 0

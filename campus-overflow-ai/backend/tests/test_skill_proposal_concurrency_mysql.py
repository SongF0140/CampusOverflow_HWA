"""仅在专用空 MySQL 库验证 Skill 提案并发回调只创建一条草稿。"""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest
from sqlalchemy import MetaData, create_engine, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.modules.governance import repository_skill, service_skill
from app.modules.governance.models import WorkflowSkill, WorkflowSkillVersion
from app.modules.governance.schemas_skill import SkillProposalCreateRequest


@pytest.fixture
def isolated_skill_mysql():
    raw = os.environ.get("CAMPUS_SKILL_TEST_MYSQL_URL")
    if not raw:
        pytest.skip("未配置 CAMPUS_SKILL_TEST_MYSQL_URL，真实 MySQL 并发验收待完成")
    url = make_url(raw)
    if url.drivername != "mysql+pymysql" or not (
        url.database or ""
    ).startswith("campus_skill_test_"):
        pytest.fail(
            "仅允许 mysql+pymysql 且库名以 campus_skill_test_ 开头的专用空库",
            pytrace=False,
        )
    engine = create_engine(
        url,
        isolation_level="REPEATABLE READ",
        connect_args={"connect_timeout": 5, "read_timeout": 10, "write_timeout": 10},
    )
    try:
        if inspect(engine).get_table_names():
            pytest.fail("隔离测试库必须为空；拒绝修改任何已有表", pytrace=False)
        Base.metadata.create_all(engine)
        try:
            yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        finally:
            owned_metadata = MetaData()
            owned_metadata.reflect(bind=engine)
            owned_metadata.drop_all(engine)
    finally:
        engine.dispose()


def test_concurrent_proposal_requests_return_one_draft(
    isolated_skill_mysql, monkeypatch: pytest.MonkeyPatch,
) -> None:
    sessions = isolated_skill_mysql
    request = SkillProposalCreateRequest.model_validate({
        "name": "并发提案",
        "task_type": "moderation_scan",
        "source_run_id": "run-concurrent-proposal",
        "content": {
            "conditions": [],
            "steps": ["读取目标"],
            "tips": [],
            "checks": ["人工审批"],
            "max_tokens": 1500,
        },
    })
    original = repository_skill.get_skill_by_source_run_id
    call_count = 0
    lock = Lock()
    barrier = Barrier(2, timeout=10)

    def synchronized_precheck(db, source_run_id):
        nonlocal call_count
        existing = original(db, source_run_id)
        with lock:
            call_count += 1
            should_wait = call_count <= 2
        if should_wait:
            barrier.wait()
        return existing

    monkeypatch.setattr(
        repository_skill, "get_skill_by_source_run_id", synchronized_precheck
    )

    def create(_):
        with sessions() as db:
            return service_skill.create_skill_proposal(db, request, "trace-concurrent")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, range(2), timeout=30))

    assert results[0].id == results[1].id
    with sessions() as db:
        assert db.execute(select(func.count()).select_from(WorkflowSkill)).scalar_one() == 1
        version_count = db.execute(
            select(func.count())
            .select_from(WorkflowSkillVersion)
            .where(WorkflowSkillVersion.source_run_id == request.source_run_id)
        ).scalar_one()
        assert version_count == 1

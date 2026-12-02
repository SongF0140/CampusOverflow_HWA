"""隔离 SQLite 验证 Skill 提案来源唯一约束的升级与回滚。"""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.config import settings


def test_skill_proposal_source_run_unique_migration_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = f"sqlite:///{(tmp_path / 'skill-proposal-unique.sqlite').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE courses (id INTEGER PRIMARY KEY)"))

    config = Config("alembic.ini")
    command.stamp(config, "rc02_system_commands")
    command.upgrade(config, "sk02_skill_proposal_source_unique")

    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO workflow_skills (id, name, task_type, status) "
            "VALUES (1, 'proposal', 'moderation_scan', 'draft')"
        ))
        connection.execute(text(
            "INSERT INTO workflow_skill_versions "
            "(skill_id, version, content, source_run_id, status) "
            "VALUES (1, 1, '{}', 'run-unique', 'draft')"
        ))

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO workflow_skill_versions "
                "(skill_id, version, content, source_run_id, status) "
                "VALUES (1, 2, '{}', 'run-unique', 'draft')"
            ))

    command.downgrade(config, "sk01_workflow_skills")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO workflow_skill_versions "
            "(skill_id, version, content, source_run_id, status) "
            "VALUES (1, 2, '{}', 'run-unique', 'draft')"
        ))
    engine.dispose()

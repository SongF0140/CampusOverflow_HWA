"""在隔离 SQLite 验证管理端性能索引迁移的建索引与回滚。"""

from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.core.config import settings

_TABLES_SQL = (
    "CREATE TABLE questions (id INTEGER PRIMARY KEY, created_at DATETIME NOT NULL)",
    "CREATE TABLE users (id INTEGER PRIMARY KEY, role VARCHAR(20) NOT NULL, "
    "status VARCHAR(20) NOT NULL)",
    "CREATE TABLE appeals (id INTEGER PRIMARY KEY, status VARCHAR(20) NOT NULL)",
    "CREATE TABLE moderation_cases (id INTEGER PRIMARY KEY, source VARCHAR(20) NOT NULL)",
)

_EXPECTED = {
    "questions": {"ix_questions_created_at"},
    "appeals": {"ix_appeals_status"},
    "moderation_cases": {"ix_moderation_cases_source"},
    "users": {"ix_users_role_status", "ix_users_status"},
}


def _index_names(engine, table: str) -> set[str]:
    return {item["name"] for item in inspect(engine).get_indexes(table)}


def test_admin_perf_indexes_migration_round_trip(tmp_path: Path, monkeypatch) -> None:
    url = f"sqlite:///{(tmp_path / 't26_indexes.sqlite').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    engine = create_engine(url)
    with engine.begin() as connection:
        for statement in _TABLES_SQL:
            connection.execute(text(statement))

    config = Config("alembic.ini")
    command.stamp(config, "t25_course_assistant")
    command.upgrade(config, "t26_admin_perf_indexes")

    for table, expected in _EXPECTED.items():
        assert expected <= _index_names(engine, table)
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == "t26_admin_perf_indexes"
        )

    command.downgrade(config, "t25_course_assistant")
    for table, expected in _EXPECTED.items():
        assert not (expected & _index_names(engine, table))

    command.upgrade(config, "t26_admin_perf_indexes")
    for table, expected in _EXPECTED.items():
        assert expected <= _index_names(engine, table)
    engine.dispose()

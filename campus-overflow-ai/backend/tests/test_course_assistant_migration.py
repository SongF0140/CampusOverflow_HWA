"""R-005 迁移：在隔离 SQLite 验证建表与删除账号级助教字段，可升级可回滚。"""

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.core.config import settings


def _prepare(engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                identity_type VARCHAR(20) NOT NULL DEFAULT 'undergraduate',
                assistant_cert_status VARCHAR(20) NOT NULL DEFAULT 'none',
                assistant_cert_applied_at DATETIME,
                assistant_cert_reviewed_by INTEGER,
                assistant_cert_reviewed_at DATETIME
            )
        """))
        connection.execute(text("CREATE TABLE courses (id INTEGER PRIMARY KEY, name TEXT)"))
        connection.execute(text(
            "INSERT INTO users (id, username, assistant_cert_status) "
            "VALUES (1, 'legacy', 'approved')"
        ))


def test_course_assistant_migration_upgrade_and_downgrade(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 't25.sqlite').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    engine = create_engine(url)
    _prepare(engine)
    config = Config("alembic.ini")

    command.stamp(config, "sk02_skill_proposal_source_unique")
    command.upgrade(config, "t25_course_assistant")

    inspector = inspect(engine)
    assert "course_assistants" in inspector.get_table_names()
    assistant_columns = {c["name"] for c in inspector.get_columns("course_assistants")}
    assert {"course_id", "user_id", "status", "applied_at", "reviewed_by"} <= assistant_columns
    user_columns = {c["name"] for c in inspector.get_columns("users")}
    assert not user_columns & {
        "assistant_cert_status", "assistant_cert_applied_at",
        "assistant_cert_reviewed_by", "assistant_cert_reviewed_at",
    }

    command.downgrade(config, "sk02_skill_proposal_source_unique")

    inspector = inspect(engine)
    assert "course_assistants" not in inspector.get_table_names()
    user_columns = {c["name"] for c in inspector.get_columns("users")}
    assert {
        "assistant_cert_status", "assistant_cert_applied_at",
        "assistant_cert_reviewed_by", "assistant_cert_reviewed_at",
    } <= user_columns
    engine.dispose()

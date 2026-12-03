from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.core.config import settings


def test_case_updated_default_migration(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'wf04.db'}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE moderation_cases (id INTEGER PRIMARY KEY, "
                "source VARCHAR(20) NOT NULL DEFAULT 'admin', "
                "created_at DATETIME NOT NULL, updated_at DATETIME NULL)"
            )
        )
        connection.execute(text(
            "INSERT INTO moderation_cases (id, source, created_at, updated_at) "
            "VALUES (1, 'admin', CURRENT_TIMESTAMP, NULL)"
        ))
        # t25_course_assistant 会批量重建 users 并引用 courses；给出最小基线供 upgrade head
        connection.execute(text(
            "CREATE TABLE users ("
            "id INTEGER PRIMARY KEY, "
            "role VARCHAR(20) NOT NULL DEFAULT 'student', "
            "status VARCHAR(20) NOT NULL DEFAULT 'active', "
            "assistant_cert_status VARCHAR(20) NOT NULL DEFAULT 'none', "
            "assistant_cert_applied_at DATETIME, "
            "assistant_cert_reviewed_by INTEGER, "
            "assistant_cert_reviewed_at DATETIME)"
        ))
        connection.execute(text("CREATE TABLE courses (id INTEGER PRIMARY KEY)"))
    monkeypatch.setattr(settings, "database_url", url)
    config = Config("alembic.ini")
    command.stamp(config, "wf03b_system_approvals")
    command.upgrade(config, "head")
    column = next(
        c for c in inspect(engine).get_columns("moderation_cases") if c["name"] == "updated_at"
    )
    assert column["default"] is not None and not column["nullable"]
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT updated_at FROM moderation_cases")).scalar() is not None
        )
    command.downgrade(config, "wf03b_system_approvals")
    column = next(
        c for c in inspect(engine).get_columns("moderation_cases") if c["name"] == "updated_at"
    )
    assert column["default"] is None and column["nullable"]
    engine.dispose()

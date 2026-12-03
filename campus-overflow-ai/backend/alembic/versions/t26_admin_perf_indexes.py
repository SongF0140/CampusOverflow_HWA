"""管理端常用筛选与排序索引（性能收口）：appears 状态、问题时间、用户角色/状态、工单来源。

只补索引，不改列与业务语义；对已存在索引保持幂等，便于测试预建 schema 后 stamp 升级。
"""

import sqlalchemy as sa
from alembic import op

revision = "t26_admin_perf_indexes"
down_revision = "t25_course_assistant"
branch_labels = None
depends_on = None

# (表, 索引名, 列)
_INDEXES = (
    ("appeals", "ix_appeals_status", ["status"]),
    ("questions", "ix_questions_created_at", ["created_at"]),
    ("users", "ix_users_role_status", ["role", "status"]),
    ("users", "ix_users_status", ["status"]),
    ("moderation_cases", "ix_moderation_cases_source", ["source"]),
)


def _existing_indexes(bind, table: str) -> set[str]:
    return {item["name"] for item in sa.inspect(bind).get_indexes(table)}


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table, name, columns in _INDEXES:
        if table not in tables or name in _existing_indexes(bind, table):
            continue
        op.create_index(name, table, columns)


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table, name, _columns in reversed(_INDEXES):
        if table not in tables or name not in _existing_indexes(bind, table):
            continue
        op.drop_index(name, table_name=table)

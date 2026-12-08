"""登录令牌可吊销（审查 P0-3）：users.token_version。

JWT 携带 ver，鉴权时与库中当前值比对；管理员强制下线时 +1，已签发令牌立即失效。
历史令牌不含 ver，按 0 处理以保持向后兼容；封禁不使用该字段（见 repository.set_banned）。
"""

from alembic import op
import sqlalchemy as sa

revision = "sec01_token_version"
down_revision = "t26_admin_perf_indexes"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    """兼容只建了部分表的迁移测试库：已存在则跳过（同 t15_edit_action 写法）。"""
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table(table) and any(
        item["name"] == column for item in inspector.get_columns(table)
    )


def upgrade():
    if not _has_column("users", "token_version"):
        op.add_column(
            "users",
            sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade():
    if _has_column("users", "token_version"):
        op.drop_column("users", "token_version")

"""登录失败限流（审查 P0-4）：login_throttles 按主体维度的失败计数与锁定。

key_hash = sha256(scope:规范化主体)，只存哈希，不落账号或 IP 原文；
scope = account（账号维度，必开）或 ip（IP 维度，需反代透传 x-forwarded-for）。
"""

from alembic import op
import sqlalchemy as sa

revision = "sec02_login_throttle"
down_revision = "sec01_token_version"
branch_labels = None
depends_on = None


def upgrade():
    # 兼容只建了部分表的迁移测试库：已存在则跳过（同 t15_edit_action 写法）
    if sa.inspect(op.get_bind()).has_table("login_throttles"):
        return
    op.create_table(
        "login_throttles",
        sa.Column("key_hash", sa.String(64), primary_key=True),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_started_at", sa.DateTime(), nullable=False),
        sa.Column("locked_until", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_login_throttles_locked_until", "login_throttles", ["locked_until"])


def downgrade():
    if not sa.inspect(op.get_bind()).has_table("login_throttles"):
        return
    op.drop_index("ix_login_throttles_locked_until", table_name="login_throttles")
    op.drop_table("login_throttles")

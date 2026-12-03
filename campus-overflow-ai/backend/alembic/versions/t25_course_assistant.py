"""课程级助教关系（R-005）：新增 course_assistants，删除账号级助教认证字段。

助教能力由账号级改为按课程授予；旧全局状态不复用，升级后需按课程重新申请。
迁移对"表/列已存在"保持幂等：测试会用当前模型预建 schema 后再 stamp 旧基线。
"""

import sqlalchemy as sa
from alembic import op

revision = "t25_course_assistant"
down_revision = "sk02_skill_proposal_source_unique"
branch_labels = None
depends_on = None

_LEGACY_COLUMNS = (
    "assistant_cert_status",
    "assistant_cert_applied_at",
    "assistant_cert_reviewed_by",
    "assistant_cert_reviewed_at",
)


def _drop_legacy_foreign_key(bind) -> None:
    """MySQL 需先删掉引用 assistant_cert_reviewed_by 的外键，SQLite 无独立约束名可跳过。"""
    if bind.dialect.name != "mysql":
        return
    for fk in sa.inspect(bind).get_foreign_keys("users"):
        if fk.get("constrained_columns") == ["assistant_cert_reviewed_by"] and fk.get("name"):
            op.drop_constraint(fk["name"], "users", type_="foreignkey")
            return


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    if "course_assistants" not in table_names:
        op.create_table(
            "course_assistants",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("course_id", sa.Integer(), sa.ForeignKey("courses.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("applied_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("course_id", "user_id", name="uq_course_assistant_user"),
        )
        op.create_index(
            "ix_course_assistants_course_status",
            "course_assistants",
            ["course_id", "status"],
        )
        op.create_index(
            "ix_course_assistants_user_status",
            "course_assistants",
            ["user_id", "status"],
        )

    # 由当前模型预建的 schema 可能已不含旧字段：只删除实际存在的列。
    if "users" in table_names:
        existing = {column["name"] for column in inspector.get_columns("users")}
        legacy_columns = [column for column in _LEGACY_COLUMNS if column in existing]
        if legacy_columns:
            _drop_legacy_foreign_key(bind)
            with op.batch_alter_table("users") as batch:
                for column in legacy_columns:
                    batch.drop_column(column)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    if "users" in table_names:
        existing = {column["name"] for column in inspector.get_columns("users")}
        missing = [column for column in _LEGACY_COLUMNS if column not in existing]
        if missing:
            with op.batch_alter_table("users") as batch:
                for column in missing:
                    if column == "assistant_cert_status":
                        batch.add_column(sa.Column(
                            column, sa.String(20), nullable=False, server_default="none"
                        ))
                    elif column == "assistant_cert_applied_at":
                        batch.add_column(sa.Column(column, sa.DateTime(), nullable=True))
                    elif column == "assistant_cert_reviewed_by":
                        batch.add_column(sa.Column(column, sa.Integer(), nullable=True))
                    else:
                        batch.add_column(sa.Column(column, sa.DateTime(), nullable=True))
                if "assistant_cert_reviewed_by" in missing:
                    batch.create_foreign_key(
                        "fk_users_assistant_cert_reviewed_by",
                        "users",
                        ["assistant_cert_reviewed_by"],
                        ["id"],
                    )

    if "course_assistants" in table_names:
        op.drop_index("ix_course_assistants_user_status", table_name="course_assistants")
        op.drop_index("ix_course_assistants_course_status", table_name="course_assistants")
        op.drop_table("course_assistants")

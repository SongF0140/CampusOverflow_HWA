"""Skill 提案来源运行唯一：并发重试时由数据库保证至多一条草稿。"""

import sqlalchemy as sa
from alembic import op

revision = "sk02_skill_proposal_source_unique"
down_revision = "sk01_workflow_skills"
branch_labels = None
depends_on = None


def upgrade():
    # MySQL 的 alembic_version.version_num 默认 VARCHAR(32)，本 revision id 为 33 字符；
    # 先拓宽再更新版本号，否则迁移 DDL 成功但版本写入报 1406。
    bind = op.get_bind()
    if bind.dialect.name == "mysql":
        op.execute("ALTER TABLE alembic_version MODIFY version_num VARCHAR(64) NOT NULL")
    # 对"索引已处于目标状态"保持幂等：测试会用当前模型预建表结构。
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("workflow_skill_versions")}
    if "ix_workflow_skill_versions_source_run_id" in indexes:
        op.drop_index(
            "ix_workflow_skill_versions_source_run_id",
            table_name="workflow_skill_versions",
        )
    if "uq_workflow_skill_versions_source_run_id" not in indexes:
        op.create_index(
            "uq_workflow_skill_versions_source_run_id",
            "workflow_skill_versions",
            ["source_run_id"],
            unique=True,
        )


def downgrade():
    bind = op.get_bind()
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("workflow_skill_versions")}
    if "uq_workflow_skill_versions_source_run_id" in indexes:
        op.drop_index(
            "uq_workflow_skill_versions_source_run_id",
            table_name="workflow_skill_versions",
        )
    if "ix_workflow_skill_versions_source_run_id" not in indexes:
        op.create_index(
            "ix_workflow_skill_versions_source_run_id",
            "workflow_skill_versions",
            ["source_run_id"],
            unique=False,
        )

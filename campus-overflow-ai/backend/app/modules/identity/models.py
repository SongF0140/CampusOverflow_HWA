# 用户模型：账号、角色、声誉与封禁状态
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    """平台用户：学生 / 教师 / 管理员共用一张表，用 role 区分。

    助教不是独立角色（spec v3）：研究生身份 + 助教认证通过 = 助教能力位，
    身份与认证字段随 T-02a 迁移落库。
    """

    __tablename__ = "users"
    __table_args__ = (
        # 管理端按角色/状态筛选；status 单列索引覆盖只筛状态的场景
        Index("ix_users_role_status", "role", "status"),
        Index("ix_users_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # 角色：student / teacher / admin
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="student")
    # 账号状态：active / banned
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    # 封禁原因（仅 status=banned 时有值，解禁时清空）
    ban_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # 限时封禁到期时间（T-15-D：仅 ban_temp 处置写入；NULL=永久封禁或未封禁。
    # 到期惰性解禁：身份解析时发现已过期即自动恢复 active，不留定时任务）
    banned_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reputation_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # 登录令牌版本（审查 P0-3）：JWT 携带该值，校验时与库中当前值比对；
    # 管理员强制下线（或将来改密）时 +1，使已签发令牌立即失效（默认 0 兼容历史令牌）。
    # 封禁不走这里：封禁由每次请求的状态复核阻断，且必须保留申诉入口（US-16）。
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bio: Mapped[str | None] = mapped_column(String(500), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 身份类型：undergraduate / postgraduate（T-02a，Q-07：研究生不是独立角色）
    # 助教能力不在此表：按课程记录在 courses.course_assistants（R-005）
    identity_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="undergraduate"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class LoginThrottle(Base):
    """登录失败计数与锁定（审查 P0-4）：只存主体哈希，不落账号或 IP 原文。

    scope=account（账号维度）或 ip（IP 维度）；超过阈值写入 locked_until，
    锁定到期后由计数窗口自然重置，不需要定时任务。
    """

    __tablename__ = "login_throttles"

    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    failures: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    window_started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class UserStatusAudit(Base):
    """封禁与解禁的追加式历史，业务层不提供更新或删除入口。"""

    __tablename__ = "user_status_audits"
    __table_args__ = (
        CheckConstraint("action IN ('ban', 'unban')", name="ck_user_status_audit_action"),
        Index("ix_user_status_audits_target_time", "target_user_id", "created_at", "id"),
        Index("ix_user_status_audits_actor_time", "actor_id", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    target_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    previous_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    new_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # MySQL DATETIME 无时区且精度为秒，应用侧截到秒，避免服务端舍入成未来时间。
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False,
        default=lambda: datetime.now(UTC).replace(tzinfo=None, microsecond=0),
    )

# identity 数据访问：查询与写入函数，仅被本模块 service 调用（架构规则 2.3-3）
# 分层基线 D-2：本文件是模块内唯一允许 import models 的地方；出参一律 schemas。
# 事务约定 D-8：本层只 flush 不 commit，事务边界（commit）在 service 用例层。
from datetime import datetime

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.modules.identity import domain
from app.modules.identity.models import LoginThrottle, User, UserStatusAudit
from app.modules.identity.schemas import (
    ReputationRankItemInternal,
    UserAuthInternal,
    UserResponse,
)


def _to_response(user: User) -> UserResponse:
    return UserResponse.model_validate(user)


def count_users(db: Session) -> int:
    """用户总数（管理端总览用，跨模块只读计数）。"""
    return int(db.query(func.count(User.id)).scalar() or 0)


def find_auth_by_account(db: Session, account: str) -> UserAuthInternal | None:
    """按用户名或邮箱查找用户（含密码哈希，供登录校验）。"""
    user = db.query(User).filter(
        or_(User.username == account, User.email == account)
    ).first()
    return UserAuthInternal.model_validate(user) if user else None


def username_or_email_exists(
    db: Session, username: str, email: str, exclude_user_id: int | None = None,
) -> bool:
    """校验用户名 / 邮箱是否被其他账号占用。"""
    query = db.query(User).filter(or_(User.username == username, User.email == email))
    if exclude_user_id is not None:
        query = query.filter(User.id != exclude_user_id)
    return query.first() is not None


def get_by_id(db: Session, user_id: int) -> UserResponse | None:
    """按主键查询用户，不存在返回 None。"""
    user = db.get(User, user_id)
    return _to_response(user) if user else None


def get_for_status_update(db: Session, user_id: int) -> UserResponse:
    """锁定并刷新目标，确保审计的前态来自本次串行状态迁移。"""
    user = db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise domain.UserNotFoundError()
    return _to_response(user)


def append_status_audit(
    db: Session, actor_id: int, action: str,
    previous: UserResponse, current: UserResponse,
) -> None:
    """只追加历史，与用户状态写入共享事务；不提交。"""
    db.add(UserStatusAudit(
        actor_id=actor_id, target_user_id=current.id, action=action,
        previous_status=previous.status, new_status=current.status,
        previous_reason=previous.ban_reason, new_reason=current.ban_reason,
    ))
    db.flush()


def get_usernames_by_ids(db: Session, user_ids: list[int]) -> dict[int, str]:
    """批量取用户名映射（跨模块公开函数的底层：courses 列表展示教师名等）。"""
    if not user_ids:
        return {}
    rows = db.query(User.id, User.username).filter(User.id.in_(user_ids)).all()
    return {user_id: username for user_id, username in rows}


def list_admin_ids(db: Session) -> list[int]:
    """全部管理员 ID（治理通知收件人：工单创建提醒，T-15-C）。"""
    rows = db.query(User.id).filter(User.role == "admin").order_by(User.id.asc()).all()
    return [row[0] for row in rows]


def adjust_user_reputation(db: Session, user_id: int, delta: int) -> None:
    """增量更新总分，参与调用方事务，不提交。"""
    db.query(User).filter(User.id == user_id).update(
        {"reputation_score": User.reputation_score + delta}, synchronize_session=False
    )
    db.flush()


def list_reputation_rank(db: Session, limit: int) -> list[ReputationRankItemInternal]:
    """累计总分榜，包含零分用户，同分按用户 ID 升序。"""
    rows = (
        db.query(User.id, User.username, User.reputation_score)
        .order_by(User.reputation_score.desc(), User.id.asc())
        .limit(limit)
        .all()
    )
    return [
        ReputationRankItemInternal(user_id=user_id, username=username, score=score)
        for user_id, username, score in rows
    ]


def create_user(
    db: Session, username: str, email: str, password_hash: str,
    role: str = domain.ROLE_STUDENT, status: str = domain.STATUS_ACTIVE,
) -> UserResponse:
    """新建用户并入库。"""
    user = User(
        username=username,
        email=email,
        password_hash=password_hash,
        role=role,
        status=status,
    )
    db.add(user)
    db.flush()  # flush 拿到自增 id；提交由 service 用例层决定（D-8）
    return _to_response(user)


def update_profile(
    db: Session, user_id: int, bio: str | None, avatar_url: str | None,
    username: str | None = None, *, submitted_fields: set[str],
) -> UserResponse:
    """更新提交的资料字段，简介和头像允许显式清空。"""
    user = db.get(User, user_id)
    if user is None:
        raise domain.UserNotFoundError()
    if username is not None:
        user.username = username
    if "bio" in submitted_fields:
        user.bio = bio
    if "avatar_url" in submitted_fields:
        user.avatar_url = avatar_url
    db.flush()
    return _to_response(user)


def set_banned(
    db: Session, user_id: int, reason: str | None, banned_until: datetime | None = None,
) -> UserResponse:
    """状态迁移：active → banned，记录封禁原因与期限（banned_until=NULL 即永久）。

    不在此处 +1 令牌版本：封禁期间由每次请求的状态复核阻断（403），
    而封禁用户的申诉救济入口（US-16）必须仍然可用；需要让令牌彻底失效时
    走管理员强制下线（revoke-sessions）。
    """
    user = db.get(User, user_id)
    if user is None:
        raise domain.UserNotFoundError()
    user.status = domain.STATUS_BANNED
    user.ban_reason = reason
    user.banned_until = banned_until
    db.flush()
    return _to_response(user)


def bump_token_version(db: Session, user_id: int) -> int:
    """令牌版本 +1（审查 P0-3）：使该账号已签发的全部令牌立即失效。"""
    user = db.get(User, user_id)
    if user is None:
        raise domain.UserNotFoundError()
    user.token_version = (user.token_version or 0) + 1
    db.flush()
    return user.token_version


def set_active(db: Session, user_id: int) -> UserResponse:
    """状态迁移：banned → active，清空封禁原因与期限。"""
    user = db.get(User, user_id)
    if user is None:
        raise domain.UserNotFoundError()
    user.status = domain.STATUS_ACTIVE
    user.ban_reason = None
    user.banned_until = None
    db.flush()
    return _to_response(user)


def restore_if_ban_expired(db: Session, user_id: int) -> bool:
    """限时封禁到期惰性解禁（T-15-D）：已过期则恢复 active 并留审计，返回是否恢复。

    供身份解析在读取用户时调用；解禁审计的操作者记 0（系统自动）。
    到期时刻由调度外惰性判定，不依赖定时任务；未到期或未封禁返回 False。
    """
    user = db.get(User, user_id)
    if user is None or user.status != domain.STATUS_BANNED or user.banned_until is None:
        return False
    if user.banned_until > datetime.now():
        return False
    previous = user
    restored = set_active(db, user_id)
    append_status_audit(db, 0, "unban", previous, restored)
    return True


def list_users(
    db: Session, page: int = 1, page_size: int = 20,
    keyword: str | None = None, role: str | None = None, status: str | None = None,
) -> tuple[list[UserResponse], int]:
    """分页查看用户列表，支持用户名模糊与角色/状态精确筛选，按 id 升序。"""
    offset = (page - 1) * page_size
    query = db.query(User)
    if keyword:
        query = query.filter(User.username.like(f"%{keyword}%"))
    if role:
        query = query.filter(User.role == role)
    if status:
        query = query.filter(User.status == status)
    total = query.count()
    users = query.order_by(User.id.asc()).offset(offset).limit(page_size).all()
    return [_to_response(u) for u in users], total


def declare_postgraduate(db: Session, user_id: int) -> UserResponse:
    """申请课程助教即声明研究生身份（幂等，不改变角色与账号状态）。"""
    user = db.get(User, user_id)
    if user is None:
        raise domain.UserNotFoundError()
    if user.identity_type != domain.IDENTITY_POSTGRADUATE:
        user.identity_type = domain.IDENTITY_POSTGRADUATE
        db.flush()
    return _to_response(user)


# ---------- 登录限流（审查 P0-4） ----------


def get_login_throttle(db: Session, key_hash: str) -> LoginThrottle | None:
    """按主体哈希读取计数行；不存在返回 None。"""
    return db.get(LoginThrottle, key_hash)


def save_login_throttle(
    db: Session, key_hash: str, scope: str, failures: int,
    window_started_at: datetime, locked_until: datetime | None,
) -> None:
    """写入或覆盖计数行（只 flush，提交由调用方用例层决定）。"""
    row = db.get(LoginThrottle, key_hash)
    if row is None:
        db.add(LoginThrottle(
            key_hash=key_hash, scope=scope, failures=failures,
            window_started_at=window_started_at, locked_until=locked_until,
        ))
    else:
        row.failures = failures
        row.window_started_at = window_started_at
        row.locked_until = locked_until
    db.flush()


def delete_login_throttle(db: Session, key_hash: str) -> None:
    """登录成功后清空该主体计数，避免历史失败持续累积。"""
    row = db.get(LoginThrottle, key_hash)
    if row is not None:
        db.delete(row)
        db.flush()

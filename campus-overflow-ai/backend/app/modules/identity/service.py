# identity 业务层：用例编排、事务边界与授权决策
# 分层基线 D-1/D-2/D-3：规则在 domain.py，ORM 留在 repository，本层不碰 HTTP 协议。
# 签名约定 D-7：入参只收基本类型（请求 schema 的拆字段留在 router），出参为响应 schema。
# 事务约定 D-8：写用例末尾显式 db.commit()，repository 只 flush 不提交。
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.logging import action_logger
from app.core.principal_cache import invalidate_principal
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.identity import domain, repository, throttle
from app.modules.identity.schemas import (
    LoginResponse,
    ReputationRankItemInternal,
    UserPublicResponse,
    UserResponse,
)


def register(db: Session, username: str, email: str, password: str) -> UserResponse:
    """用户注册：校验用户名/邮箱唯一，哈希密码后入库，默认学生角色。"""
    if repository.username_or_email_exists(db, username, email):
        raise domain.AccountExistsError()
    user = repository.create_user(
        db,
        username=username,
        email=email,
        password_hash=hash_password(password),
    )
    db.commit()
    return user


def login(
    db: Session, account: str, password: str, client_ip: str | None = None,
) -> LoginResponse:
    """登录：支持用户名或邮箱，校验密码后签发 JWT；封禁账号拒绝登录。

    登录限流（审查 P0-4）：锁定期内直接 429，不进入密码校验；校验失败与成功分别
    计数/清零。密码错误时才计失败，避免"账号不存在"与"密码错误"被区分出额外信号。
    """
    throttle.check_login_allowed(db, account, client_ip)
    user = repository.find_auth_by_account(db, account)
    if not user or not verify_password(password, user.password_hash):
        throttle.record_login_failure(db, account, client_ip)
        raise domain.WrongCredentialsError()
    domain.ensure_not_banned(user.status)
    throttle.clear_login_failures(db, account, client_ip)
    # 令牌版本随签发写入（审查 P0-3）：改密/封禁/强制下线后旧令牌立即失效
    token = create_access_token(user.id, user.role, user.token_version)
    return LoginResponse(access_token=token, user=UserResponse.model_validate(user))


def revoke_sessions(db: Session, user_id: int, actor_id: int) -> int:
    """管理员强制下线（审查 P0-3）：令牌版本 +1，该账号已签发令牌全部失效。

    与封禁解耦：账号仍可正常再次登录，拿到的是新版本令牌。
    """
    try:
        version = repository.bump_token_version(db, user_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    invalidate_principal(user_id)
    action_logger.info(
        "user_sessions_revoked user_id=%s actor_id=%s token_version=%s",
        user_id, actor_id, version,
    )
    return version


def get_by_id(db: Session, user_id: int) -> UserResponse:
    """按 ID 查询用户，不存在抛 UserNotFoundError。"""
    user = repository.get_by_id(db, user_id)
    if not user:
        raise domain.UserNotFoundError()
    return user


def get_governance_snapshot(db: Session, user_id: int, *, for_update: bool = False) -> dict:
    """只读治理版本字段；锁定读取不执行惰性解禁。"""
    try:
        user = (
            repository.get_for_status_update(db, user_id) if for_update else get_by_id(db, user_id)
        )
    except domain.UserNotFoundError:
        return {"state": "missing"}
    fields = {"role", "status", "identity_type", "ban_reason", "banned_until"}
    return {"state": user.status, **user.model_dump(mode="json", include=fields)}


def get_me(db: Session, user_id: int) -> UserResponse:
    """获取当前登录用户完整信息（含邮箱）。"""
    return get_by_id(db, user_id)


def get_public(db: Session, user_id: int) -> UserPublicResponse:
    """获取用户公开信息（不含邮箱）。"""
    return UserPublicResponse.model_validate(get_by_id(db, user_id))


def get_usernames_by_ids(db: Session, user_ids: list[int]) -> dict[int, str]:
    """跨模块公开函数（分层基线 D-5）：批量取 id→用户名映射，供 courses 等展示。"""
    return repository.get_usernames_by_ids(db, user_ids)


def get_admin_ids(db: Session) -> list[int]:
    """跨模块公开函数（D-5）：全部管理员 ID（治理通知收件人，T-15-C）。"""
    return repository.list_admin_ids(db)


def adjust_user_reputation(db: Session, user_id: int, delta: int) -> None:
    """内部积分协作函数：共用调用方 Session，由外层用例提交（D-8）。"""
    repository.adjust_user_reputation(db, user_id, delta)


def list_reputation_rank(db: Session, limit: int) -> list[ReputationRankItemInternal]:
    """跨模块累计总分榜查询，不暴露用户 ORM。"""
    return repository.list_reputation_rank(db, limit)


def update_profile(
    db: Session, user_id: int, bio: str | None, avatar_url: str | None,
    username: str | None = None, *, submitted_fields: set[str],
) -> UserResponse:
    """更新本人资料，昵称沿用账号唯一性规则。"""
    try:
        current = get_by_id(db, user_id)
        if username is not None and repository.username_or_email_exists(
            db, username, current.email, user_id,
        ):
            raise domain.AccountExistsError()
        user = repository.update_profile(
            db, user_id, bio, avatar_url, username, submitted_fields=submitted_fields,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise domain.AccountExistsError() from exc
    except Exception:
        db.rollback()
        raise
    return user


def ban_user(
    db: Session, user_id: int, reason: str | None, actor_id: int,
) -> UserResponse:
    """封禁状态与持久审计原子提交，操作者来自接口鉴权上下文。"""
    try:
        previous = repository.get_for_status_update(db, user_id)
        domain.ensure_can_ban(previous.role)
        banned = repository.set_banned(db, user_id, reason)
        repository.append_status_audit(db, actor_id, "ban", previous, banned)
        db.commit()
    except Exception:
        db.rollback()
        raise
    invalidate_principal(user_id)
    return banned


def unban_user(db: Session, user_id: int, actor_id: int) -> UserResponse:
    """当前原因清空但历史保留；重复解禁仍成功并留痕。"""
    try:
        previous = repository.get_for_status_update(db, user_id)
        user = repository.set_active(db, user_id)
        repository.append_status_audit(db, actor_id, "unban", previous, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    invalidate_principal(user_id)
    return user


# ---------- 治理封禁（US-14，governance 模块专用：只 flush，不 commit） ----------
#
# 人工审核已在 governance 入口完成；工单留痕与用户状态由 governance service
# 在同一事务内提交，失败整体回滚。与 ban_user 的权限/审计规则完全一致，
# 仅事务边界不同。


def moderation_probe_user(db: Session, user_id: int) -> str:
    """封禁前探针：返回 ready / missing / banned。

    限时封禁已到期的用户先惰性解禁（flush 由调用方事务提交），视为 ready——
    到期后允许再次处置，也允许其正常登录。
    """
    if repository.restore_if_ban_expired(db, user_id):
        return domain.MOD_USER_READY
    user = repository.get_by_id(db, user_id)
    if user is None:
        return domain.MOD_USER_MISSING
    if user.status == domain.STATUS_BANNED:
        return domain.MOD_USER_BANNED
    return domain.MOD_USER_READY


def moderation_ban_user(
    db: Session, user_id: int, reason: str | None, actor_id: int,
    duration_days: int | None = None,
) -> UserResponse:
    """治理封禁：状态迁移 + 审计追加，只 flush；最后一个管理员封禁仍被拒绝。

    duration_days 为空即永久封禁；给定天数写入 banned_until（T-15-D ban_temp），
    到期由身份解析惰性解禁。
    """
    previous = repository.get_for_status_update(db, user_id)
    domain.ensure_can_ban(previous.role)
    banned_until = None
    if duration_days is not None:
        banned_until = datetime.now() + timedelta(days=duration_days)
    banned = repository.set_banned(db, user_id, reason, banned_until)
    repository.append_status_audit(db, actor_id, "ban", previous, banned)
    return banned


def moderation_warn_user(
    db: Session, user_id: int, reason: str, actor_id: int,
) -> None:
    """治理警告（T-15-D）：不改账号状态与内容，仅审计留痕（通知由调用方发送）。

    US-14 警告动作的执行侧形态：可追溯的正式记录，目标用户随后收到通知。
    """
    user = repository.get_by_id(db, user_id)
    if user is None:
        raise domain.UserNotFoundError()


def list_users(
    db: Session, page: int = 1, page_size: int = 20,
    keyword: str | None = None, role: str | None = None, status: str | None = None,
) -> tuple[list[UserResponse], int]:
    """管理员分页查看用户列表（返回完整信息），keyword/role/status 服务端筛选。"""
    return repository.list_users(db, page, page_size, keyword, role, status)


def count_users(db: Session) -> int:
    """跨模块公开函数：管理端总览用户总数。"""
    return repository.count_users(db)


def declare_postgraduate(db: Session, user_id: int) -> UserResponse:
    """课程助教申请时声明研究生身份；事务边界由调用方（courses.service）提交。"""
    return repository.declare_postgraduate(db, user_id)

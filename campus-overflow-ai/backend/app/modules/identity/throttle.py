# 登录限流（审查 P0-4）：账号维度必开，IP 维度需反代透传 x-forwarded-for 才启用。
# 只存主体哈希（sha256），不落账号或 IP 原文；失败计数超阈值后写入 locked_until，
# 锁定到期由计数窗口自然重置，不需要定时任务。
# 事务约定：本模块的写用例自行提交（登录失败本身不改变业务数据，失败也要留痕）。
import hashlib
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.identity import domain, repository

SCOPE_ACCOUNT = "account"
SCOPE_IP = "ip"


def _now() -> datetime:
    """数据库口径的 naive UTC（与其余模块 DateTime 列一致）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _key(scope: str, subject: str) -> str:
    return hashlib.sha256(f"{scope}:{subject}".encode("utf-8")).hexdigest()


def _lock_remaining_seconds(locked_until: datetime | None, now: datetime) -> int:
    if locked_until is None or locked_until <= now:
        return 0
    return max(1, math.ceil((locked_until - now).total_seconds()))


def _raise_locked(remaining: int) -> None:
    minutes = max(1, math.ceil(remaining / 60))
    raise domain.LoginLockedError(f"登录失败次数过多，请在 {minutes} 分钟后重试")


def check_login_allowed(db: Session, account: str, client_ip: str | None) -> None:
    """登录前检查：账号或 IP 处于锁定期则直接 429，不进入密码校验。"""
    if not settings.login_throttle_enabled:
        return
    now = _now()
    account_row = repository.get_login_throttle(db, _key(SCOPE_ACCOUNT, _normalize(account)))
    remaining = _lock_remaining_seconds(
        account_row.locked_until if account_row else None, now
    )
    if remaining > 0:
        _raise_locked(remaining)
    if client_ip and settings.login_ip_throttle_enabled:
        ip_row = repository.get_login_throttle(db, _key(SCOPE_IP, client_ip))
        ip_remaining = _lock_remaining_seconds(ip_row.locked_until if ip_row else None, now)
        if ip_remaining > 0:
            _raise_locked(ip_remaining)


def record_login_failure(db: Session, account: str, client_ip: str | None) -> None:
    """记录一次失败：账号维度必计；IP 维度仅在开启且拿到真实 IP 时计。"""
    if not settings.login_throttle_enabled:
        return
    now = _now()
    _bump(db, SCOPE_ACCOUNT, _normalize(account), settings.login_max_failures, now)
    if client_ip and settings.login_ip_throttle_enabled:
        _bump(db, SCOPE_IP, client_ip, settings.login_ip_max_failures, now)
    db.commit()


def clear_login_failures(db: Session, account: str, client_ip: str | None) -> None:
    """登录成功后清空计数，避免历史失败在窗口内继续生效。"""
    if not settings.login_throttle_enabled:
        return
    repository.delete_login_throttle(db, _key(SCOPE_ACCOUNT, _normalize(account)))
    if client_ip and settings.login_ip_throttle_enabled:
        repository.delete_login_throttle(db, _key(SCOPE_IP, client_ip))
    db.commit()


def _normalize(account: str) -> str:
    """账号归一：去空格并小写，避免同一账号因大小写/空格绕开计数。"""
    return account.strip().lower()


def _bump(db: Session, scope: str, subject: str, max_failures: int, now: datetime) -> None:
    key = _key(scope, subject)
    row = repository.get_login_throttle(db, key)
    window = timedelta(seconds=settings.login_window_seconds)
    lock = timedelta(seconds=settings.login_lock_seconds)
    if row is None or row.window_started_at + window <= now:
        # 首次失败或窗口已过：重新计数，同时解除旧的锁定残留
        failures = 1
        window_started_at = now
        locked_until = None
    else:
        failures = row.failures + 1
        window_started_at = row.window_started_at
        locked_until = row.locked_until
    if failures >= max_failures:
        locked_until = now + lock
    repository.save_login_throttle(
        db, key, scope, failures, window_started_at, locked_until
    )

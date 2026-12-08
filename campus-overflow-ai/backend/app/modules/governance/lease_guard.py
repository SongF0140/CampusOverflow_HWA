# 槽位租约守卫（审查 P0-2）：把 fencing_token 从"申请/续租/释放"扩展到每一条内部请求。
#
# 背景：租约过期被其他任务接管后，旧执行者的写路径原本没有任何校验，
# 仍可继续建单、打标、写运行记录。本守卫在 /internal/agent 请求上校验
# X-Lease-* 三头：携带即必须有效（租约存在、token 匹配、未过期），
# 打开 agent_lease_required 后写请求必须携带，从而杜绝"无租约写入"的回退路径。
#
# 位置说明：本文件在 governance 模块内而非 core，避免 core 反向 import modules。
import secrets
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.modules.governance.models import AgentSlotLease

INTERNAL_PREFIX = "/internal/agent"
# 租约自身的申请/续租/释放/排队接口不能要求先有租约（否则是循环依赖）：
# 它们已各自用 fencing_token 或排队票据自证身份。
EXEMPT_PREFIXES = ("/internal/agent/slot-leases",)
LEASE_KINDS = ("qa", "governance", "maintenance")
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _deny(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def lease_guard(
    request: Request,
    db: Session = Depends(get_db),
    x_lease_kind: Annotated[str | None, Header(alias="X-Lease-Kind")] = None,
    x_lease_no: Annotated[int | None, Header(alias="X-Lease-No")] = None,
    x_lease_token: Annotated[str | None, Header(alias="X-Lease-Token")] = None,
) -> str | None:
    """校验内部请求携带的槽位租约；返回有效的 fencing_token（未携带时为 None）。"""
    if not request.url.path.startswith(INTERNAL_PREFIX):
        return None
    if request.url.path.startswith(EXEMPT_PREFIXES):
        return None
    if x_lease_kind is None and x_lease_no is None and x_lease_token is None:
        # 未携带租约：仅在强制模式下拒绝写请求（读请求保持可用，便于排障与巡检读取）
        if settings.agent_lease_required and request.method not in READ_METHODS:
            raise _deny("缺少租约标识：写操作必须来自有效槽位")
        return None
    if (
        x_lease_kind not in LEASE_KINDS
        or x_lease_no is None
        or not x_lease_token
        or x_lease_no < 1
    ):
        raise _deny("租约标识不完整或类型非法")

    row = db.get(AgentSlotLease, (x_lease_kind, x_lease_no))
    if row is None:
        raise _deny("租约已失效或被释放，停止写入并重新申请槽位")
    if not secrets.compare_digest(row.fencing_token, x_lease_token):
        raise _deny("租约已被其他实例接管，停止写入")
    if row.lease_expires_at <= _now():
        raise _deny("租约已过期，停止写入并重新申请槽位")
    return row.fencing_token


LeaseCheck = Annotated[str | None, Depends(lease_guard)]

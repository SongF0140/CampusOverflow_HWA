# identity 路由层：入参出参校验、权限依赖注入、调 service、返回统一响应
# 分层基线 D-2：本层不 import models、不触碰 ORM 对象。
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.permissions import get_current_user, require_roles
from app.core.response import ok
from app.db.session import get_db
from app.modules.identity import service
from app.modules.identity.schemas import (
    AdminUserBanRequest,
    UserLoginRequest,
    UserRegisterRequest,
    UserUpdateRequest,
)

auth_router = APIRouter(prefix="/api/auth", tags=["认证"])
users_router = APIRouter(prefix="/api/users", tags=["用户"])


@auth_router.post("/register")
def register(req: UserRegisterRequest, db: Session = Depends(get_db)) -> dict:
    """用户注册：默认学生角色。"""
    user = service.register(db, req.username, req.email, req.password)
    return ok(user.model_dump(), "注册成功")


def _client_ip(request: Request) -> str | None:
    """登录限流的 IP 维度输入：只认反代透传的 X-Forwarded-For 首段。

    未透传时返回 None（不启用 IP 维度），避免把 BFF/反代自身地址当成所有用户的
    同一个 IP，从而让单个计数桶变成全局锁定开关。
    """
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return None
    first = forwarded.split(",")[0].strip()
    return first or None


@auth_router.post("/login")
def login(req: UserLoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    """用户登录：支持用户名或邮箱，返回 JWT token；失败次数超限返回 429。"""
    result = service.login(db, req.account, req.password, _client_ip(request))
    return ok(result.model_dump(), "登录成功")


@users_router.get("/me")
def get_me(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """获取当前登录用户完整信息（含邮箱）。"""
    user = service.get_me(db, current_user.id)
    return ok(user.model_dump())


@users_router.patch("/me")
def update_me(
    req: UserUpdateRequest,
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """更新当前用户个人资料。"""
    user = service.update_profile(
        db, current_user.id, req.bio, req.avatar_url, username=req.username,
        submitted_fields=req.model_fields_set,
    )
    return ok(user.model_dump(), "资料更新成功")


# 助教认证已改为按课程授予：申请/审核接口见 courses 模块（R-005）。


@users_router.get("/{user_id}")
def get_user(user_id: int, db: Session = Depends(get_db)) -> dict:
    """按 ID 查看用户公开信息（不含邮箱，无需登录）。"""
    user = service.get_public(db, user_id)
    return ok(user.model_dump())


# ---------- 管理员接口 ----------

@users_router.get("")
def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=100, description="按用户名模糊筛选"),
    role: str | None = Query(
        None, pattern="^(student|teacher|admin)$", description="按角色精确筛选"
    ),
    status: str | None = Query(
        None, pattern="^(active|banned)$", description="按账号状态精确筛选"
    ),
    _admin=Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """管理员：分页查看用户列表（完整信息），支持服务端筛选。"""
    users, total = service.list_users(
        db, page, page_size,
        keyword=keyword.strip() if keyword else None,
        role=role, status=status,
    )
    data = {
        "items": [u.model_dump() for u in users],
        "total": total,
        "page": page,
        "page_size": page_size,
    }
    return ok(data)


@users_router.post("/{user_id}/ban")
def ban_user(
    user_id: int,
    req: AdminUserBanRequest,
    admin=Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """管理员：封禁用户（记录封禁原因）。"""
    user = service.ban_user(db, user_id, req.reason, admin.id)
    return ok(user.model_dump(), "用户已封禁")


@users_router.post("/{user_id}/unban")
def unban_user(
    user_id: int,
    admin=Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """管理员：解禁用户。"""
    user = service.unban_user(db, user_id, admin.id)
    return ok(user.model_dump(), "用户已解禁")


@users_router.post("/{user_id}/revoke-sessions")
def revoke_sessions(
    user_id: int,
    admin=Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    """管理员：强制下线（审查 P0-3）。令牌版本 +1，该账号已签发令牌立即失效。

    用于凭证泄露后的止损：账号保持 active，被强制下线者重新登录即可继续使用。
    """
    version = service.revoke_sessions(db, user_id, admin.id)
    return ok({"user_id": user_id, "token_version": version}, "该账号的登录状态已全部失效")

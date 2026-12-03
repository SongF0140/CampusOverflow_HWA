# 权限依赖：当前用户解析、角色校验、能力位（三端差异全部收敛在本文件）
# 例外说明：架构规则"core 不得 import modules"的唯一豁免点——
# get_current_user 内部读取 identity 的 User ORM 完成鉴权，
# 对外只输出轻量 UserPrincipal，ORM 细节不泄漏到任何 router。
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.principal_cache import principal_cache
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.identity.domain import has_role
from app.modules.identity.models import User

# 认证依赖：从 Authorization Bearer Token 解析当前登录用户；未登录或 token 无效返回 401。
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


@dataclass(frozen=True)
class UserPrincipal:
    """当前登录用户的轻量身份（不含 ORM 与隐私字段），router 层唯一接触的用户形态。"""

    id: int
    role: str
    status: str
    # 身份类型（R-005）：助教能力按课程判定，不放在 principal 上，避免全局能力位
    identity_type: str = "undergraduate"


def _load_principal(db: Session, user_id: int) -> UserPrincipal:
    """按 id 读取用户并校验状态；缺失/封禁照常抛 401/403，不进缓存。"""
    try:
        user = db.get(User, user_id)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    if user.status == "banned":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被封禁")
    return UserPrincipal(
        id=user.id,
        role=user.role,
        status=user.status,
        identity_type=user.identity_type,
    )


def _user_id_from_token(token: str | None) -> int:
    """解析 Bearer token 的 sub；未登录/签名无效/sub 非数字统一 401。"""
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录已过期")
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    try:
        # sub 非数字的合法签名 token（伪造或历史错误签发）按无效凭证处理，不 500
        return int(payload["sub"])
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效"
        ) from None


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserPrincipal:
    """从 Authorization Bearer Token 解析当前登录用户；未登录或 token 无效返回 401。"""
    user_id = _user_id_from_token(token)
    return principal_cache.get_or_set(user_id, lambda: _load_principal(db, user_id))


def get_current_user_fresh(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserPrincipal:
    """敏感内部接口专用：跳过 principal 缓存，按数据库当前角色/状态复核。

    Agent 内部接口（运行记录、审批等待、用户检索）需要在身份解析后再次确认
    当前账号仍有效；封禁或角色撤销必须立刻生效，不能等 10s TTL。
    """
    return _load_principal(db, _user_id_from_token(token))


def get_current_user_allow_banned(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserPrincipal:
    """申诉专用身份解析（US-16）：与 get_current_user 唯一差异是不拒绝 banned 状态。

    封禁用户的申诉权是被处置者的法定救济入口（spec US-16"作为被封禁用户，
    我希望提交申诉"）；身份仍以数据库真值校验（token 无效/用户不存在照常 401），
    仅放行状态字段，不放宽其他任何权限语义。
    """
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录已过期")
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    try:
        user = db.get(User, int(payload["sub"]))
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录凭证无效")
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    return UserPrincipal(
        id=user.id,
        role=user.role,
        status=user.status,
        identity_type=user.identity_type,
    )


# 常用类型别名：路由中以 current_user: CurrentUser 注入当前用户
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
# 敏感内部接口：每次请求按数据库复核，不复用缓存
FreshCurrentUser = Annotated[UserPrincipal, Depends(get_current_user_fresh)]


def get_optional_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserPrincipal | None:
    """可选 Bearer 认证：未携带 Authorization 头返回 None（供混合认证回退服务 token）。

    与 get_current_user 的区别仅在"无头"场景；一旦携带 Bearer token，
    非法/用户不存在/封禁均照常 401/403，不静默回退，避免身份通道混淆。
    """
    if not token:
        return None
    return get_current_user(token, db)


def require_roles(*roles: str):
    """角色校验：管理员继承教师业务权限，其他未获准角色返回 403。"""

    def checker(current_user: UserPrincipal = Depends(get_current_user)) -> UserPrincipal:
        if not any(has_role(current_user.role, role) for role in roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")
        return current_user

    return checker

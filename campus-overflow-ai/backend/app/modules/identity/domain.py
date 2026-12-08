# identity 领域规则：账号状态机、不变量与领域异常
# 铁律：零框架依赖——本文件不得 import fastapi / sqlalchemy / pydantic，可直接单测。
from app.core.domain_error import DomainError

# ---------- 领域常量 ----------

ROLE_STUDENT = "student"
ROLE_TEACHER = "teacher"
ROLE_ADMIN = "admin"


def has_role(actual_role: str, required_role: str) -> bool:
    """管理员继承教师业务权限，不自动继承学生或助教能力位。"""
    return actual_role == required_role or (
        actual_role == ROLE_ADMIN and required_role == ROLE_TEACHER
    )

STATUS_ACTIVE = "active"
STATUS_BANNED = "banned"

# 治理封禁探针状态（US-14，供 governance 模块跨模块调用）
MOD_USER_READY = "ready"
MOD_USER_MISSING = "missing"
MOD_USER_BANNED = "banned"

# 身份类型：助教能力位的身份前提（Q-07，研究生不是独立角色）
IDENTITY_UNDERGRADUATE = "undergraduate"
IDENTITY_POSTGRADUATE = "postgraduate"

# ---------- 领域异常（http_status 由 core/errors.py 统一映射） ----------


class UserNotFoundError(DomainError):
    """用户不存在。"""

    http_status = 404


class AccountExistsError(DomainError):
    """用户名或邮箱已被注册。"""

    http_status = 400


class WrongCredentialsError(DomainError):
    """账号或密码错误。"""

    http_status = 401


class UserBannedError(DomainError):
    """账号已被封禁，请联系管理员。"""

    http_status = 403


class AdminBanDeniedError(DomainError):
    """不能封禁管理员账号。"""

    http_status = 400


class LoginLockedError(DomainError):
    """登录失败次数过多，账号短时间锁定（审查 P0-4）。"""

    http_status = 429
    reason_code = "login_locked"


# ---------- 不变量与规则 ----------


def ensure_not_banned(status: str) -> None:
    """不变量：被封禁账号不得登录或执行写互动。"""
    if status == STATUS_BANNED:
        raise UserBannedError()


def ensure_can_ban(role: str) -> None:
    """不变量：管理员账号不可被封禁。"""
    if role == ROLE_ADMIN:
        raise AdminBanDeniedError()


def is_postgraduate_student(role: str, identity_type: str) -> bool:
    """助教能力位的前置身份（US-20 / Q-07）：学生角色 + 研究生身份。

    是否获批某门课程由 courses.course_assistants 判定（R-005），不在本函数内。
    """
    return role == ROLE_STUDENT and identity_type == IDENTITY_POSTGRADUATE

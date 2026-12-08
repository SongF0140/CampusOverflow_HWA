# 安全工具：密码哈希与 JWT 签发/验证
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings


def hash_password(plain_password: str) -> str:
    """使用 bcrypt 哈希明文密码，返回可存储的哈希字符串。"""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """校验明文密码与存储的哈希是否匹配。"""
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(user_id: int, role: str, token_version: int = 0) -> str:
    """签发 JWT access token，payload 包含 user_id、role 与令牌版本。

    ver 与 users.token_version 比对（审查 P0-3）：服务端 +1 即让已签发令牌失效。
    """
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "role": role,
        "ver": int(token_version),
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def token_version_of(payload: dict) -> int:
    """取令牌版本；历史令牌不含 ver，按 0 处理（与 users.token_version 默认值一致）。"""
    raw = payload.get("ver", 0)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def decode_access_token(token: str) -> dict | None:
    """验证并解析 JWT，失败返回 None（过期、签名错误等）。"""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return payload
    except jwt.PyJWTError:
        return None

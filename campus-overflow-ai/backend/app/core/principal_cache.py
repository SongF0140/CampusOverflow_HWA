# 登录主体短 TTL 缓存：无 Web 框架依赖，service 写路径可安全调用失效。
from app.core.cache import TTLCache
from app.core.config import settings

# 每个请求少一次用户查库；封禁/角色变更最迟 TTL 后生效
principal_cache = TTLCache(ttl_seconds=settings.principal_cache_ttl_seconds, max_entries=2048)


def invalidate_principal(user_id: int) -> None:
    """写路径显式失效（封禁、解禁、身份类型变更）。"""
    principal_cache.delete(user_id)

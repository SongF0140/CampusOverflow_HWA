import type { UserMe } from "@/shared/types/auth";

// 服务端身份短 TTL 缓存：与后端 principal_cache_ttl_seconds=10 同口径。
// 仅缓存 /api/users/me 的成功结果；无框架依赖，BFF 登出可按 Token 显式失效。
const CACHE_TTL_MS = 10_000;
const CACHE_MAX_ENTRIES = 2048;

interface CacheEntry {
  expiresAt: number;
  me: UserMe;
}

const meCache = new Map<string, CacheEntry>();

/** 命中未过期条目时返回身份；未命中或已过期返回 undefined。 */
export function readServerMeCache(token: string, now: number): UserMe | undefined {
  const entry = meCache.get(token);
  if (!entry) return undefined;
  if (now >= entry.expiresAt) {
    meCache.delete(token);
    return undefined;
  }
  // LRU：命中后移到末尾，容量超限时淘汰最久未使用的 Token
  meCache.delete(token);
  meCache.set(token, entry);
  return entry.me;
}

export function writeServerMeCache(token: string, me: UserMe, now: number): void {
  meCache.set(token, { expiresAt: now + CACHE_TTL_MS, me });
  while (meCache.size > CACHE_MAX_ENTRIES) {
    const oldest = meCache.keys().next().value;
    if (oldest === undefined) break;
    meCache.delete(oldest);
  }
}

/** 按 Token 显式失效（登出）；只删除该会话，不影响同进程其他用户。 */
export function invalidateServerMe(token: string): void {
  meCache.delete(token);
}

/** 清空全部条目（测试隔离用）。 */
export function clearServerMeCache(): void {
  meCache.clear();
}

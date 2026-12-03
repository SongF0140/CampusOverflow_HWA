import { cookies, headers } from "next/headers";

import type { UserMe } from "@/shared/types/auth";

import { tokenCookieName } from "./token-cookie";

const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN ?? "http://localhost:8000";
const FETCH_TIMEOUT_MS = Number(process.env.BACKEND_FETCH_TIMEOUT_MS ?? 5_000);
const COOKIE_PREFIX = "co_token_";
const ME_PATH = "/api/users/me";

// 与后端 principal 缓存同口径（principal_cache_ttl_seconds=10）：
// 布局切换/并发渲染时避免每次多打一次 /api/users/me；角色或封禁变更最迟 10s 生效，
// 且真实数据请求仍由 FastAPI 逐次鉴权，缓存只影响页面外壳可见性。
const CACHE_TTL_MS = 10_000;
const CACHE_MAX_ENTRIES = 2048;

interface CookieItem {
  name: string;
  value: string;
}

interface CacheEntry {
  expiresAt: number;
  me: UserMe;
}

const meCache = new Map<string, CacheEntry>();
// 同一个 Token 并发未命中时复用同一次后端请求，避免布局与页面同时渲染造成重复往返
const inflight = new Map<string, Promise<UserMe | null>>();

/** 按当前请求端口选 Cookie；端口缺失时退回同前缀任意一个（生产单域名通常只有一个）。 */
function pickToken(items: CookieItem[], rawUrl: string): string | null {
  const preferred = items.find((item) => item.name === tokenCookieName(rawUrl));
  if (preferred?.value) return preferred.value;
  return items.find((item) => item.name.startsWith(COOKIE_PREFIX))?.value ?? null;
}

async function requestUrl(): Promise<string> {
  const headerStore = await headers();
  const host = headerStore.get("x-forwarded-host") ?? headerStore.get("host") ?? "localhost";
  const proto = headerStore.get("x-forwarded-proto") ?? "http";
  return `${proto}://${host}`;
}

/** 命中未过期条目时返回身份；未命中或已过期返回 undefined。 */
function readCache(token: string, now: number): UserMe | undefined {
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

function writeCache(token: string, me: UserMe, now: number): void {
  meCache.set(token, { expiresAt: now + CACHE_TTL_MS, me });
  while (meCache.size > CACHE_MAX_ENTRIES) {
    const oldest = meCache.keys().next().value;
    if (oldest === undefined) break;
    meCache.delete(oldest);
  }
}

/** 清空身份缓存（登出或测试隔离用）。 */
export function clearServerMeCache(): void {
  meCache.clear();
}

async function fetchMe(token: string): Promise<UserMe | null> {
  try {
    const response = await fetch(`${BACKEND_ORIGIN}${ME_PATH}`, {
      headers: { authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (!response.ok) return null;
    const body = (await response.json()) as { data?: UserMe } | null;
    const me = body?.data ?? null;
    // 只缓存成功身份；401/超时等失败不写入，避免坏凭证或后端抖动被放大成 10s 的误判
    if (me) writeCache(token, me, Date.now());
    return me;
  } catch {
    // 超时或网络错误：按未登录处理，由页面展示登录入口；记录交给 BFF/后端日志
    return null;
  }
}

/**
 * 读取当前请求的登录 Cookie，调用后端 `/api/users/me` 验签并返回可信身份。
 * 无 Cookie、凭证失效、后端不可达一律返回 null（按未登录处理），不把异常抛到页面。
 * 成功身份按 Token 缓存 10s，并合并同一 Token 的并发请求。
 */
export async function getServerMe(): Promise<UserMe | null> {
  const jar = await cookies();
  const token = pickToken(jar.getAll(), await requestUrl());
  if (!token) return null;

  const cached = readCache(token, Date.now());
  if (cached !== undefined) return cached;

  const pending = inflight.get(token);
  if (pending) return pending;

  const request = fetchMe(token).finally(() => {
    inflight.delete(token);
  });
  inflight.set(token, request);
  return request;
}

import { cookies, headers } from "next/headers";

import type { UserMe } from "@/shared/types/auth";

import { tokenCookieName } from "./token-cookie";

const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN ?? "http://localhost:8000";
const FETCH_TIMEOUT_MS = Number(process.env.BACKEND_FETCH_TIMEOUT_MS ?? 5_000);
const COOKIE_PREFIX = "co_token_";
const ME_PATH = "/api/users/me";

interface CookieItem {
  name: string;
  value: string;
}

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

/**
 * 读取当前请求的登录 Cookie，调用后端 `/api/users/me` 验签并返回可信身份。
 * 无 Cookie、凭证失效、后端不可达一律返回 null（按未登录处理），不把异常抛到页面。
 */
export async function getServerMe(): Promise<UserMe | null> {
  const jar = await cookies();
  const token = pickToken(jar.getAll(), await requestUrl());
  if (!token) return null;

  try {
    const response = await fetch(`${BACKEND_ORIGIN}${ME_PATH}`, {
      headers: { authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (!response.ok) return null;
    const body = (await response.json()) as { data?: UserMe } | null;
    return body?.data ?? null;
  } catch {
    // 超时或网络错误：按未登录处理，由页面展示登录入口；记录交给 BFF/后端日志
    return null;
  }
}

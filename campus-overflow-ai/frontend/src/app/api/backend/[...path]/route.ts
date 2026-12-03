// BFF 业务转发：/api/backend/api/** → FastAPI :8000（T-01 起提供，二阶段注入登录态与 trace id）
import type { BackendLoginResult } from "@/shared/types/auth";
import { tokenCookieName } from "@/shared/utils/token-cookie";

export const dynamic = "force-dynamic";

const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN ?? "http://localhost:8000";
// 上游超时放宽：普通接口 60s、导出接口 300s；扩容由多 worker/多线程承担（ADR-012）
const FETCH_TIMEOUT_MS = Number(process.env.BACKEND_FETCH_TIMEOUT_MS ?? 60_000);
const EXPORT_TIMEOUT_MS = Number(process.env.BACKEND_EXPORT_TIMEOUT_MS ?? 300_000);

// 登录态用 HttpOnly Cookie 保存，前端组件不读取 token（见 前端服务需求文档 §3.3）
// Cookie 名按端口区分：Cookie 不按端口隔离，否则三端并行登录互相覆盖
const TOKEN_MAX_AGE = 60 * 60 * 24; // 24h，与后端 jwt_expire_minutes 对齐

/** 导出类接口允许更长的上游耗时。 */
function fetchTimeout(route: string): number {
  return route.endsWith("/export") ? EXPORT_TIMEOUT_MS : FETCH_TIMEOUT_MS;
}

// 只允许转发后端业务前缀：避免 /api/backend 退化为任意代理（含内部接口与路径穿越）
const ALLOWED_PATH_PREFIXES = new Set(["api"]);

/** 首段白名单 + 拒绝 . / .. 与解码后含路径分隔符的分段。 */
function isAllowedPath(path: string[]): boolean {
  if (path.length === 0 || !ALLOWED_PATH_PREFIXES.has(path[0])) return false;
  return path.every((segment) => {
    let decoded: string;
    try {
      decoded = decodeURIComponent(segment);
    } catch {
      return false;
    }
    return (
      decoded !== "." &&
      decoded !== ".." &&
      !decoded.includes("/") &&
      !decoded.includes("\\")
    );
  });
}

/** 网关错误：统一结构、带 trace 与重试提示，不暴露上游地址或异常细节。 */
function gatewayError(status: 502 | 503 | 504, traceId: string): Response {
  return Response.json(
    {
      code: status,
      data: null,
      message: status === 504 ? "上游服务响应超时，请稍后重试" : "上游服务暂不可用，请稍后重试",
    },
    { status, headers: { "x-trace-id": traceId, "retry-after": "5" } },
  );
}

interface TokenReadResult {
  token: string | null;
  /** Cookie 值无法解码（被篡改或损坏）时为 true，需要清除该 Cookie */
  malformed: boolean;
}

function readToken(request: Request): TokenReadResult {
  const name = tokenCookieName(request.url);
  const cookie = request.headers.get("cookie");
  if (!cookie) return { token: null, malformed: false };
  const hit = cookie
    .split(";")
    .map((item) => item.trim())
    .find((item) => item.startsWith(`${name}=`));
  if (!hit) return { token: null, malformed: false };
  try {
    return { token: decodeURIComponent(hit.slice(name.length + 1)), malformed: false };
  } catch {
    // 非法 % 转义等：按未登录继续处理，不要抛错导致 BFF 返回 500
    return { token: null, malformed: true };
  }
}

function cookieSecure(): string {
  // 生产默认加 Secure（HTTPS）；HTTP 隔离环境用 COOKIE_SECURE=false 显式覆盖，
  // 否则浏览器会丢弃 Secure Cookie，表现为登录无反应
  return process.env.NODE_ENV === "production" && process.env.COOKIE_SECURE !== "false"
    ? "; Secure"
    : "";
}

function tokenCookie(token: string, name: string): string {
  const secure = cookieSecure();
  return `${name}=${encodeURIComponent(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${TOKEN_MAX_AGE}${secure}`;
}

function clearCookie(name: string): string {
  const secure = cookieSecure();
  return `${name}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0${secure}`;
}

async function proxy(
  request: Request,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await ctx.params;
  if (!isAllowedPath(path)) {
    console.warn(JSON.stringify({ event: "bff_path_rejected", route: path.join("/") }));
    return Response.json(
      { code: 400, data: null, message: "请求路径不合法" },
      { status: 400 },
    );
  }
  const incoming = new URL(request.url);
  // 浏览器统一调 /api/backend/api/**，转发时去掉 /api/backend 前缀
  const target = `${BACKEND_ORIGIN}/${path.join("/")}${incoming.search}`;
  const route = path.join("/");

  // 退出登录：后端 JWT 无状态，无对应接口，由 BFF 清 Cookie 即可（幂等）
  if (route === "api/auth/logout") {
    return Response.json(
      { code: 200, data: null, message: "已退出登录" },
      { headers: { "set-cookie": clearCookie(tokenCookieName(request.url)) } },
    );
  }

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  // 从 HttpOnly Cookie 读 JWT 注入 Authorization
  const { token, malformed } = readToken(request);
  if (token) headers.set("authorization", `Bearer ${token}`);
  // 链路追踪：透传或生成 x-trace-id
  const traceId = request.headers.get("x-trace-id") ?? crypto.randomUUID();
  headers.set("x-trace-id", traceId);

  const body = ["GET", "HEAD"].includes(request.method)
    ? undefined
    : await request.text();

  let resp: Response;
  try {
    resp = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(fetchTimeout(route)),
    });
  } catch (error) {
    // Node 的超时错误可能是 DOMException 而非 Error，不能只用 instanceof Error 判断
    const errorName = typeof error === "object" && error !== null && "name" in error
      ? String(error.name)
      : "";
    const isTimeout = errorName === "TimeoutError" || errorName === "AbortError";
    console.error(JSON.stringify({
      event: "bff_upstream_error",
      trace_id: traceId,
      route,
      reason: isTimeout ? "timeout" : "network",
    }));
    return gatewayError(isTimeout ? 504 : 502, traceId);
  }

  const upstreamType = resp.headers.get("content-type") ?? "";
  // 文件导出（如周报 CSV）：透传下载文件名，BFF 不解析文件内容
  const disposition = resp.headers.get("content-disposition");

  // 上游 5xx 不透传正文：HTML 堆栈或内部地址可能泄露主机、依赖与凭证线索
  if (resp.status >= 500) {
    await resp.body?.cancel();
    console.error(JSON.stringify({
      event: "bff_upstream_error",
      trace_id: traceId,
      route,
      reason: "upstream_status",
      upstream_status: resp.status,
      upstream_type: upstreamType,
    }));
    return gatewayError(resp.status === 503 ? 503 : 502, traceId);
  }

  // 上游 2xx 非 JSON/非文件：视为契约异常，避免把纯文本错误页当成功响应
  const isJson = upstreamType.toLowerCase().includes("json");
  const isFile = Boolean(disposition) || route.endsWith("/export");
  if (resp.ok && !isJson && !isFile) {
    await resp.body?.cancel();
    console.error(JSON.stringify({
      event: "bff_upstream_error",
      trace_id: traceId,
      route,
      reason: "unexpected_content_type",
      upstream_status: resp.status,
      upstream_type: upstreamType,
    }));
    return gatewayError(502, traceId);
  }

  // 按字节透传：文件导出（如带 BOM 的 CSV）不会被文本解码破坏
  const bytes = await resp.arrayBuffer();
  const responseHeaders = new Headers({
    "content-type": upstreamType || "application/json",
  });
  if (disposition) responseHeaders.set("content-disposition", disposition);

  // 损坏的 Cookie：清掉它，并按未登录继续返回后端结果
  if (malformed) {
    responseHeaders.append("set-cookie", clearCookie(tokenCookieName(request.url)));
  }

  // 登录成功：把 access_token 写进 HttpOnly Cookie，响应体里不带出 token
  if (route === "api/auth/login" && resp.ok) {
    let parsed: { code?: number; data?: Partial<BackendLoginResult>; message?: string } | null = null;
    try {
      const text = new TextDecoder().decode(bytes);
      parsed = JSON.parse(text) as { code?: number; data?: Partial<BackendLoginResult>; message?: string };
    } catch {
      parsed = null;
    }
    if (parsed) {
      const accessToken = parsed.data?.access_token;
      if (accessToken && parsed.data) {
        responseHeaders.append("set-cookie", tokenCookie(accessToken, tokenCookieName(request.url)));
        delete parsed.data?.access_token;
      }
      return Response.json(parsed, { status: resp.status, headers: responseHeaders });
    }
  }

  // 凭证已失效（如 token 过期）：清掉死 Cookie，避免后续请求一直带无效令牌
  if (resp.status === 401 && token) {
    responseHeaders.append("set-cookie", clearCookie(tokenCookieName(request.url)));
  }

  return new Response(bytes, {
    status: resp.status,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;

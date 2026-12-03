// 路由守卫纯函数：只做「是否需要登录」的 UX 层前置判断。
// 角色判断已搬到服务端 layout（app/admin/layout.tsx、app/teacher/layout.tsx）：
// 那里读取 HttpOnly Cookie 后调用后端 /api/users/me 验签，用可信身份决定路由可见性。
// 边缘层（Edge）不解码、不信任 JWT 内容——伪造 Cookie 里的 role 不会影响准入。

// 受保护前缀（页面控件级设计说明 §1 + 前端服务需求文档 §3.6）：
// 其余页面（问题广场 / 课程 / 榜单 / 搜索 / 用户主页 / 403 / design）游客可浏览
const PROTECTED_PREFIXES = [
  "/teacher",
  "/admin",
  "/me",
  "/notifications",
  "/questions/new",
  "/appeals/new",
];

// /questions/[id]/edit：动态段形态单独匹配
const QUESTION_EDIT_PATTERN = /^\/questions\/[^/]+\/edit\/?$/;

export function isProtectedPath(pathname: string): boolean {
  if (QUESTION_EDIT_PATTERN.test(pathname)) return true;
  return PROTECTED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export interface GuardDecision {
  action: "allow" | "redirect";
  destination?: string;
}

function loginRedirect(pathname: string, search: string): GuardDecision {
  // returnTo 带原路径与查询串（如 /teacher/moderation?case_id=1），登录后回原页
  const returnTo = encodeURIComponent(`${pathname}${search}`);
  return { action: "redirect", destination: `/auth/login?returnTo=${returnTo}` };
}

/**
 * 守卫判定主入口（只看登录态，不看角色）：
 * - 受保护路径没有登录 Cookie → 302 /auth/login?returnTo=<原路径>
 * - 其余一律放行；角色鉴权由服务端 layout 与 FastAPI 接口层负责
 *
 * 注意：Cookie 存在不代表凭证有效。伪造/过期凭证由服务端 layout 调后端识别后
 * 跳登录或 /403，边缘层不再通过 payload 猜测角色。
 */
export function decideGuard(
  pathname: string,
  token: string | null | undefined,
  search = "",
): GuardDecision {
  if (!isProtectedPath(pathname)) return { action: "allow" };
  if (!token) return loginRedirect(pathname, search);
  return { action: "allow" };
}

// Cookie 作用域只含域名/路径/协议，不区分端口（RFC 6265）。
// 因此「同域不同端口」的三端并行登录必须用不同 Cookie 名，否则登录态互相覆盖，
// 表现为：在 3010 登录教师后，3000 的学生会话也被顶掉，或页面停在旧角色。
const BASE_NAME = "co_token";

/** 按请求 URL 的端口生成 Cookie 名；URL 无法解析时退回基础名。 */
export function tokenCookieName(rawUrl: string): string {
  try {
    const url = new URL(rawUrl);
    const port = url.port || (url.protocol === "https:" ? "443" : "80");
    return `${BASE_NAME}_${port}`;
  } catch {
    return BASE_NAME;
  }
}

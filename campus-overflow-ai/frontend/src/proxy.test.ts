// proxy（Next.js 16 middleware 约定）集成测试：边缘层只判断登录态，不做角色准入。
// 角色准入已移到 app/admin、app/teacher 的服务端 layout（读 Cookie 后调用后端验签）。
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { proxy } from "./proxy";

// 结构合法但签名任意的 JWT：修复后边缘层不得读取其中 role。
function makeForgedToken(role: string): string {
  const encode = (value: object) =>
    btoa(JSON.stringify(value)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ sub: "1", role })}.forged`;
}

const call = (path: string, token?: string, port = 3000) =>
  proxy(
    new NextRequest(`http://localhost:${port}${path}`, {
      headers: token ? { cookie: `co_token_${port}=${token}` } : undefined,
    }),
  );

/** 302 响应的 Location；放行时返回 null */
const locationOf = (path: string, token?: string): string | null =>
  call(path, token).headers.get("location");

describe("proxy：受保护页未登录", () => {
  it("跳登录页并带 returnTo（含查询串）", () => {
    expect(locationOf("/teacher")).toBe(
      "http://localhost:3000/auth/login?returnTo=%2Fteacher",
    );
    expect(locationOf("/teacher/moderation?case_id=1")).toBe(
      "http://localhost:3000/auth/login?returnTo=%2Fteacher%2Fmoderation%3Fcase_id%3D1",
    );
  });
});

describe("proxy：不再按 JWT 角色分流", () => {
  it("伪造任意角色的 Token 都只按登录态放行，交给服务端 layout 判定", () => {
    for (const role of ["student", "teacher", "admin", "root"]) {
      for (const path of ["/admin", "/admin/users", "/teacher/courses"]) {
        const response = call(path, makeForgedToken(role));
        expect(response.headers.get("location"), `${role} ${path}`).toBeNull();
        expect(response.status, `${role} ${path}`).toBe(200);
      }
    }
  });
});

describe("proxy：放行路径", () => {
  it("公开页与携带 Cookie 的受保护页不产生跳转", () => {
    for (const [path, token] of [
      ["/", undefined],
      ["/courses", undefined],
      ["/questions/12", undefined],
      ["/403", undefined],
      ["/admin", makeForgedToken("admin")],
      ["/me", "any-cookie-value"],
    ] as Array<[string, string | undefined]>) {
      const response = call(path, token);
      expect(response.headers.get("location"), path).toBeNull();
      expect(response.status, path).toBe(200);
    }
  });
});

describe("proxy：端口隔离", () => {
  it("3010 不读取 3000 的登录 Cookie", () => {
    const response = proxy(
      new NextRequest("http://localhost:3010/me", {
        headers: { cookie: `co_token_3000=${makeForgedToken("student")}` },
      }),
    );
    expect(response.headers.get("location")).toBe(
      "http://localhost:3010/auth/login?returnTo=%2Fme",
    );
  });
});

describe("proxy：登录页", () => {
  it("携带 Cookie 也放行，由服务端按验签身份决定是否跳首页", () => {
    expect(locationOf("/auth/login", makeForgedToken("admin"))).toBeNull();
    expect(locationOf("/auth/register", makeForgedToken("student"))).toBeNull();
  });
});

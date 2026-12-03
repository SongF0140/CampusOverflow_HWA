import { describe, expect, it } from "vitest";

import { decideGuard, isProtectedPath } from "./guard";

// 伪造一个结构合法但没有签名的 JWT：修复后边缘层不得再读取 payload 里的 role。
function makeForgedToken(role: string): string {
  const encode = (value: object) =>
    btoa(JSON.stringify(value)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
  return `${encode({ alg: "HS256", typ: "JWT" })}.${encode({ sub: "1", role })}.forged`;
}

describe("isProtectedPath", () => {
  it("受保护前缀与 /questions/[id]/edit 命中", () => {
    for (const path of [
      "/teacher",
      "/teacher/courses",
      "/admin",
      "/admin/users",
      "/me",
      "/me/memories",
      "/notifications",
      "/questions/new",
      "/questions/12/edit",
      "/appeals/new",
    ]) {
      expect(isProtectedPath(path), path).toBe(true);
    }
  });

  it("公开页与相近路径不命中", () => {
    for (const path of [
      "/",
      "/courses",
      "/rankings",
      "/search",
      "/questions/12",
      "/questions/12/edit/preview",
      "/auth/login",
      "/403",
    ]) {
      expect(isProtectedPath(path), path).toBe(false);
    }
  });
});

describe("decideGuard：未登录（无 Cookie）", () => {
  const cases: Array<[string, string]> = [
    ["/teacher", "/auth/login?returnTo=%2Fteacher"],
    ["/teacher/moderation", "/auth/login?returnTo=%2Fteacher%2Fmoderation"],
    ["/admin", "/auth/login?returnTo=%2Fadmin"],
    ["/me", "/auth/login?returnTo=%2Fme"],
    ["/notifications", "/auth/login?returnTo=%2Fnotifications"],
    ["/questions/new", "/auth/login?returnTo=%2Fquestions%2Fnew"],
    ["/questions/12/edit", "/auth/login?returnTo=%2Fquestions%2F12%2Fedit"],
    ["/appeals/new", "/auth/login?returnTo=%2Fappeals%2Fnew"],
  ];

  it.each(cases)("访问 %s → 302 登录页并带 returnTo", (path, destination) => {
    expect(decideGuard(path, null)).toEqual({ action: "redirect", destination });
  });

  it("returnTo 保留查询串", () => {
    expect(decideGuard("/teacher", null, "?case_id=1")).toEqual({
      action: "redirect",
      destination: "/auth/login?returnTo=%2Fteacher%3Fcase_id%3D1",
    });
  });

  it("公开页与登录页放行", () => {
    for (const path of ["/", "/courses", "/questions/12", "/auth/login", "/403"]) {
      expect(decideGuard(path, null)).toEqual({ action: "allow" });
    }
  });
});

describe("decideGuard：边缘层不再信任 JWT 内容", () => {
  // 回归：修复前 /admin 仅 admin 放行、/teacher 拦 admin，均来自未验签 payload。
  // 修复后边缘只判断“是否携带登录 Cookie”，角色由服务端 layout 调后端验签后判定。
  it("任意角色的伪造 Token 都不会在边缘被放行或拦下，只按登录态处理", () => {
    for (const role of ["student", "teacher", "admin", "root"]) {
      for (const path of ["/admin", "/admin/users", "/teacher", "/teacher/courses"]) {
        expect(decideGuard(path, makeForgedToken(role)), `${role} ${path}`).toEqual({
          action: "allow",
        });
      }
    }
  });

  it("受保护页只要带 Cookie 就交给服务端 layout 判定", () => {
    expect(decideGuard("/me", "any-cookie-value")).toEqual({ action: "allow" });
  });

  it("登录/注册页不再按 JWT 角色跳首页，交给服务端判定", () => {
    for (const role of ["student", "teacher", "admin"]) {
      expect(decideGuard("/auth/login", makeForgedToken(role))).toEqual({ action: "allow" });
      expect(decideGuard("/auth/register", makeForgedToken(role))).toEqual({ action: "allow" });
    }
  });
});

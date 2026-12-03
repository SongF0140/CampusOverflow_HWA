import { describe, expect, it } from "vitest";

import { decideAdminAccess, decideTeacherAccess, homePathForRole } from "./access-policy";

const me = (role: "student" | "teacher" | "admin") => ({ role });

describe("decideAdminAccess：管理端准入基于服务端身份", () => {
  it("未登录 → login", () => {
    expect(decideAdminAccess(null)).toBe("login");
  });

  it("仅 admin 放行，其他角色 → forbidden", () => {
    expect(decideAdminAccess(me("admin"))).toBe("allow");
    expect(decideAdminAccess(me("teacher"))).toBe("forbidden");
    expect(decideAdminAccess(me("student"))).toBe("forbidden");
  });
});

describe("decideTeacherAccess：教师域准入基于服务端身份", () => {
  it("未登录 → login", () => {
    expect(decideTeacherAccess(null)).toBe("login");
  });

  it("管理员不进入教师端；教师与学生交给页面级助教守卫细分", () => {
    expect(decideTeacherAccess(me("admin"))).toBe("forbidden");
    expect(decideTeacherAccess(me("teacher"))).toBe("allow");
    expect(decideTeacherAccess(me("student"))).toBe("allow");
  });
});

describe("homePathForRole", () => {
  it("按角色落到对应端首页", () => {
    expect(homePathForRole("admin")).toBe("/admin");
    expect(homePathForRole("teacher")).toBe("/teacher");
    expect(homePathForRole("student")).toBe("/");
  });
});

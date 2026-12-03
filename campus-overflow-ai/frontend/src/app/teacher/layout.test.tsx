import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  me: null as { role: "student" | "teacher" | "admin" } | null,
  redirect: vi.fn((url: string) => {
    throw new Error(`redirect:${url}`);
  }),
}));

vi.mock("next/navigation", () => ({ redirect: mocks.redirect }));
vi.mock("@/shared/utils/server-auth", () => ({ getServerMe: async () => mocks.me }));
vi.mock("@/features/layout/TeacherShell", () => ({
  TeacherShell: ({ children }: { children: ReactNode }) => children,
}));
vi.mock("@/features/layout/TeacherGuard", () => ({
  TeacherGuard: ({ children }: { children: ReactNode }) => children,
}));

import TeacherLayout from "./layout";

const renderLayout = () => TeacherLayout({ children: null });

beforeEach(() => {
  mocks.redirect.mockClear();
});

describe("TeacherLayout：服务端验签后才渲染教师端", () => {
  it("无有效身份（含伪造 Cookie）→ 跳登录页", async () => {
    mocks.me = null;
    await expect(renderLayout()).rejects.toThrow("redirect:/auth/login?returnTo=%2Fteacher");
  });

  it("管理员不进入教师端 → /403", async () => {
    mocks.me = { role: "admin" };
    await expect(renderLayout()).rejects.toThrow("redirect:/403");
  });

  it("教师与学生放行，学生范围交页面级助教守卫细分", async () => {
    for (const role of ["teacher", "student"] as const) {
      mocks.me = { role };
      await expect(renderLayout()).resolves.toBeTruthy();
    }
    expect(mocks.redirect).not.toHaveBeenCalled();
  });
});

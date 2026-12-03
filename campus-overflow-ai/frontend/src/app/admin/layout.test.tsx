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
vi.mock("@/features/layout/AdminShell", () => ({
  AdminShell: ({ children }: { children: ReactNode }) => children,
}));

import AdminLayout from "./layout";

const renderLayout = () => AdminLayout({ children: null });

beforeEach(() => {
  mocks.redirect.mockClear();
});

describe("AdminLayout：服务端验签后才渲染管理端", () => {
  it("无有效身份（含伪造 Cookie）→ 跳登录页", async () => {
    mocks.me = null;
    await expect(renderLayout()).rejects.toThrow("redirect:/auth/login?returnTo=%2Fadmin");
  });

  it("非管理员 → /403，不渲染管理端", async () => {
    for (const role of ["student", "teacher"] as const) {
      mocks.me = { role };
      await expect(renderLayout()).rejects.toThrow("redirect:/403");
    }
  });

  it("管理员放行", async () => {
    mocks.me = { role: "admin" };
    await expect(renderLayout()).resolves.toBeTruthy();
    expect(mocks.redirect).not.toHaveBeenCalled();
  });
});

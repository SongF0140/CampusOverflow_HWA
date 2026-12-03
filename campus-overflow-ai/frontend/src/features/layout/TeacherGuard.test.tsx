import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  session: {
    me: null as unknown,
    status: "authed",
    loadMe: null as unknown,
    assistantCourseIds: [] as number[],
  },
  pathname: "/teacher",
}));

vi.mock("@/shared/stores/session-store", () => ({
  useSessionStore: (selector: (state: typeof mocks.session) => unknown) => selector(mocks.session),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
}));

import type { UserMe } from "@/shared/types/auth";

import { TeacherGuard } from "./TeacherGuard";

function user(patch: Partial<UserMe>): UserMe {
  return {
    id: 1,
    username: "someone",
    email: "someone@campus.edu",
    role: "student",
    status: "active",
    ban_reason: null,
    identity_type: "undergraduate",
    reputation_score: 0,
    bio: null,
    avatar_url: null,
    created_at: "2026-09-01T10:00:00+08:00",
    ...patch,
  };
}

function renderGuard() {
  return render(
    <TeacherGuard>
      <p>教师端子页面</p>
    </TeacherGuard>,
  );
}

beforeEach(() => {
  mocks.session.status = "authed";
  mocks.session.me = user({ role: "teacher" });
  mocks.session.loadMe = async () => {};
  mocks.session.assistantCourseIds = [];
  mocks.pathname = "/teacher";
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("TeacherGuard", () => {
  it("教师放行子页面", () => {
    renderGuard();
    expect(screen.getByText("教师端子页面")).toBeTruthy();
  });

  it("管理员不再放行教师页", () => {
    mocks.session.me = user({ role: "admin" });
    renderGuard();
    expect(screen.getByText("你当前的角色没有访问权限")).toBeTruthy();
    expect(screen.queryByText("教师端子页面")).toBeNull();
  });

  it("认证研究生助教可进教师工作台", () => {
    mocks.session.me = user({
      role: "student",
      identity_type: "postgraduate",
    });
    mocks.session.assistantCourseIds = [1];
    renderGuard();
    expect(screen.getByText("教师端子页面")).toBeTruthy();
  });

  it("认证研究生助教可进课程列表，但不能进课程管理详情", () => {
    mocks.session.me = user({
      role: "student",
      identity_type: "postgraduate",
    });
    mocks.session.assistantCourseIds = [1];
    mocks.pathname = "/teacher/courses";
    renderGuard();
    expect(screen.getByText("教师端子页面")).toBeTruthy();
    cleanup();

    mocks.pathname = "/teacher/courses/42";
    renderGuard();
    expect(screen.getByText("你当前的角色没有访问权限")).toBeTruthy();
    expect(screen.queryByText("教师端子页面")).toBeNull();
  });

  it("认证研究生助教可进教学助手", () => {
    mocks.session.me = user({
      role: "student",
      identity_type: "postgraduate",
    });
    mocks.session.assistantCourseIds = [1];
    mocks.pathname = "/teacher/assistant";
    renderGuard();
    expect(screen.getByText("教师端子页面")).toBeTruthy();
  });

  it("认证研究生助教不能进治理工作台与认证审核", () => {
    mocks.session.me = user({
      role: "student",
      identity_type: "postgraduate",
    });
    mocks.session.assistantCourseIds = [1];

    for (const path of ["/teacher/moderation", "/teacher/certify"]) {
      mocks.pathname = path;
      renderGuard();
      expect(screen.getByText("你当前的角色没有访问权限")).toBeTruthy();
      expect(screen.queryByText("教师端子页面")).toBeNull();
      cleanup();
    }
  });

  it("普通学生不放行", () => {
    mocks.session.me = user({ role: "student" });
    renderGuard();
    expect(screen.queryByText("教师端子页面")).toBeNull();
  });

  it("登录态未就绪时渲染骨架，不渲染子页面", () => {
    mocks.session.status = "loading";
    mocks.session.me = null;
    renderGuard();
    expect(screen.queryByText("教师端子页面")).toBeNull();
  });

  it("未登录（guest）不渲染子页面", () => {
    mocks.session.status = "guest";
    mocks.session.me = null;
    renderGuard();
    expect(screen.queryByText("教师端子页面")).toBeNull();
  });
});

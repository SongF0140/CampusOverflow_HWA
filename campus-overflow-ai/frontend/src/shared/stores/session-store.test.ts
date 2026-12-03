import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/client";
import type { UserMe } from "@/shared/types/auth";

// 测试密码：运行时生成（避免源码硬编码凭据）
const TEST_PASSWORD = `Aa1!${crypto.randomUUID().slice(0, 8)}`;

// mock 掉真实接口层：store 测试不依赖网络
const mocks = vi.hoisted(() => ({
  login: vi.fn(),
  logout: vi.fn(),
  getMe: vi.fn(),
  myAssistantApplications: vi.fn(),
}));

vi.mock("@/api/auth", () => ({
  login: mocks.login,
  logout: mocks.logout,
  fetchMe: mocks.getMe,
}));

vi.mock("@/api/users", () => ({
  getMe: mocks.getMe,
}));

vi.mock("@/api/courses", () => ({
  fetchMyAssistantApplications: mocks.myAssistantApplications,
}));

import { homePathFor, useSessionStore } from "./session-store";

const fakeMe: UserMe = {
  id: 1,
  username: "stu001",
  email: "stu001@campus.edu",
  role: "student",
  status: "active",
  ban_reason: null,
  identity_type: "undergraduate",
  reputation_score: 20,
  bio: null,
  avatar_url: null,
  created_at: "2026-09-01T08:00:00",
};

beforeEach(() => {
  useSessionStore.setState({
    me: null,
    status: "loading",
    assistantApplications: [],
    assistantCourseIds: [],
  });
  mocks.login.mockReset();
  mocks.logout.mockReset();
  mocks.getMe.mockReset();
  mocks.myAssistantApplications.mockReset();
  mocks.myAssistantApplications.mockResolvedValue({ items: [] });
});

describe("session-store.loadMe", () => {
  it("成功时置 authed 并写入 me", async () => {
    mocks.getMe.mockResolvedValue(fakeMe);

    await useSessionStore.getState().loadMe();

    expect(useSessionStore.getState().status).toBe("authed");
    expect(useSessionStore.getState().me).toEqual(fakeMe);
  });

  it("写入本人助教申请，并只把 approved 课程放进 assistantCourseIds（R-005）", async () => {
    mocks.getMe.mockResolvedValue(fakeMe);
    mocks.myAssistantApplications.mockResolvedValue({
      items: [
        { course_id: 3, course_name: "数据结构", status: "approved", applied_at: "2026-12-01T00:00:00", reviewed_at: null },
        { course_id: 5, course_name: "操作系统", status: "pending", applied_at: "2026-12-02T00:00:00", reviewed_at: null },
      ],
    });

    await useSessionStore.getState().loadMe();

    expect(useSessionStore.getState().assistantApplications).toHaveLength(2);
    expect(useSessionStore.getState().assistantCourseIds).toEqual([3]);
  });

  it("401 时回退 guest 且清空 me（不自动跳转，由调用方决定）", async () => {
    mocks.getMe.mockRejectedValue(new ApiError(401, "未登录"));

    await useSessionStore.getState().loadMe();

    expect(useSessionStore.getState().status).toBe("guest");
    expect(useSessionStore.getState().me).toBeNull();
  });

  it("未登录时先置 loading（页面骨架屏依赖该三态）", async () => {
    let statusDuringFetch: string | null = null;
    mocks.getMe.mockImplementation(async () => {
      statusDuringFetch = useSessionStore.getState().status;
      return fakeMe;
    });

    await useSessionStore.getState().loadMe();

    expect(statusDuringFetch).toBe("loading");
  });

  // 回归：status 退回 loading 会让按 status 卸载子页面的 TeacherGuard 反复重挂子页面 → 无限请求
  it("已有登录态时静默刷新，不退回 loading，并更新 me", async () => {
    useSessionStore.setState({ me: fakeMe, status: "authed" });
    let statusDuringFetch: string | null = null;
    mocks.getMe.mockImplementation(async () => {
      statusDuringFetch = useSessionStore.getState().status;
      return { ...fakeMe, bio: "刷新后的简介" };
    });

    await useSessionStore.getState().loadMe();

    expect(statusDuringFetch).toBe("authed");
    expect(useSessionStore.getState().status).toBe("authed");
    expect(useSessionStore.getState().me?.bio).toBe("刷新后的简介");
  });
});

describe("session-store.signIn / logout", () => {
  it("登录成功置 authed 并返回用户", async () => {
    mocks.login.mockResolvedValue({
      access_token: "unused",
      token_type: "bearer",
      user: fakeMe,
    });

    const me = await useSessionStore.getState().signIn("stu001", TEST_PASSWORD);

    expect(me).toEqual(fakeMe);
    expect(useSessionStore.getState().status).toBe("authed");
    expect(mocks.login).toHaveBeenCalledWith({
      account: "stu001",
      password: TEST_PASSWORD,
    });
  });

  it("退出时调用登出接口，接口失败也照样清为 guest", async () => {
    useSessionStore.setState({ me: fakeMe, status: "authed" });
    mocks.logout.mockRejectedValue(new ApiError(500, "网络异常"));

    // 登出接口失败会向上抛出，但本地状态必须在 finally 中清理
    await expect(useSessionStore.getState().logout()).rejects.toBeInstanceOf(ApiError);

    expect(mocks.logout).toHaveBeenCalledTimes(1);
    expect(useSessionStore.getState().me).toBeNull();
    expect(useSessionStore.getState().status).toBe("guest");
  });
});

describe("homePathFor", () => {
  it("按角色落到对应首页", () => {
    expect(homePathFor("admin")).toBe("/admin");
    expect(homePathFor("teacher")).toBe("/teacher");
    expect(homePathFor("student")).toBe("/");
  });
});

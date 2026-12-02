import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  session: {
    me: { username: "student01", role: "student" } as { username: string; role: string },
    status: "authed",
    loadMe: vi.fn(),
    logout: vi.fn(),
  },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
  usePathname: () => "/",
}));
vi.mock("@/shared/stores/session-store", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/shared/stores/session-store")>();
  return {
    ...actual,
    useSessionStore: (selector: (state: unknown) => unknown) => selector(mocks.session),
  };
});
vi.mock("@/shared/stores/notification-store", () => ({
  useNotificationStore: (selector: (state: unknown) => unknown) =>
    selector({ unreadCount: 5, load: vi.fn() }),
}));

import { TopNav } from "./TopNav";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mocks.session.me = { username: "student01", role: "student" };
});

describe("TopNav", () => {
  it("宽屏主导航：课程 / 榜单 / 通知（带未读徽标）/ 提问 / 用户名进个人中心", () => {
    render(<TopNav />);
    const nav = screen.getByRole("navigation", { name: "主导航" });

    expect(within(nav).getByRole("link", { name: "课程" }).getAttribute("href")).toBe("/courses");
    expect(within(nav).getByRole("link", { name: "榜单" }).getAttribute("href")).toBe("/rankings");
    expect(within(nav).getByRole("link", { name: /通知/ }).getAttribute("href")).toBe(
      "/notifications",
    );
    expect(within(nav).getByText("5")).toBeTruthy();
    expect(within(nav).getByRole("link", { name: "＋ 提问" }).getAttribute("href")).toBe(
      "/questions/new",
    );
    expect(within(nav).getByRole("link", { name: "student01" }).getAttribute("href")).toBe("/me");
  });

  it("教师登录后主导航与抽屉都显示教师工作台入口", () => {
    mocks.session.me = { username: "teacher01", role: "teacher" };
    render(<TopNav />);
    const nav = screen.getByRole("navigation", { name: "主导航" });
    const drawer = screen.getByRole("navigation", { name: "窄屏主导航" });

    expect(within(nav).getByRole("link", { name: "教师工作台" }).getAttribute("href")).toBe(
      "/teacher",
    );
    expect(within(drawer).getByRole("link", { name: "教师工作台" }).getAttribute("href")).toBe(
      "/teacher",
    );
  });

  it("管理员登录后主导航与抽屉都显示管理后台入口", () => {
    mocks.session.me = { username: "admin01", role: "admin" };
    render(<TopNav />);
    const nav = screen.getByRole("navigation", { name: "主导航" });
    const drawer = screen.getByRole("navigation", { name: "窄屏主导航" });

    expect(within(nav).getByRole("link", { name: "管理后台" }).getAttribute("href")).toBe("/admin");
    expect(within(drawer).getByRole("link", { name: "管理后台" }).getAttribute("href")).toBe(
      "/admin",
    );
  });

  it("学生登录后不显示工作台入口", () => {
    render(<TopNav />);
    const nav = screen.getByRole("navigation", { name: "主导航" });

    expect(within(nav).queryByRole("link", { name: /教师工作台|管理后台/ })).toBeNull();
  });

  it("窄屏抽屉：课程 / 榜单 / 通知 / 个人中心同样可达（主导航折叠不丢入口）", () => {
    render(<TopNav />);
    const drawer = screen.getByRole("navigation", { name: "窄屏主导航" });

    expect(within(drawer).getByRole("link", { name: "课程" }).getAttribute("href")).toBe("/courses");
    expect(within(drawer).getByRole("link", { name: "榜单" }).getAttribute("href")).toBe("/rankings");
    expect(within(drawer).getByRole("link", { name: /通知/ }).getAttribute("href")).toBe(
      "/notifications",
    );
    expect(within(drawer).getByRole("link", { name: /个人中心/ }).getAttribute("href")).toBe("/me");
  });

  // 回归：原来跳到 `/?keyword=`，而广场不处理 keyword（只认 course_id/tag_id/sort/unresolved），
  // 表现为"搜索框敲回车没反应"——搜索要归搜索页
  it("搜索框回车跳搜索页 /search?q=，关键词去除首尾空格", () => {
    render(<TopNav />);
    const input = screen.getAllByLabelText("全站搜索")[0];
    fireEvent.change(input, { target: { value: "  二分  " } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(mocks.push).toHaveBeenCalledWith("/search?q=" + encodeURIComponent("二分"));
  });

  it("搜索框为空时回首页", () => {
    render(<TopNav />);
    const input = screen.getAllByLabelText("全站搜索")[0];
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(mocks.push).toHaveBeenCalledWith("/");
  });
});

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  fetchMyCourses: vi.fn(),
  fetchCourses: vi.fn(),
  createCourse: vi.fn(),
  push: vi.fn(),
  role: "teacher",
  identity_type: "undergraduate",
  assistantCourseIds: [] as number[],
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: mocks.push }) }));
vi.mock("@/api/courses", () => ({
  fetchMyCourses: mocks.fetchMyCourses,
  fetchCourses: mocks.fetchCourses,
  createCourse: mocks.createCourse,
}));
vi.mock("@/shared/stores/session-store", () => ({
  useSessionStore: (selector: (state: unknown) => unknown) =>
    selector({
      me: {
        role: mocks.role,
        username: "teacher01",
        identity_type: mocks.identity_type,
      },
      status: "authed",
      loadMe: vi.fn(),
      assistantCourseIds: mocks.assistantCourseIds,
    }),
}));

import { TeacherCourseList } from "./TeacherCourseList";

const COURSES = [
  {
    id: 1,
    name: "数据结构",
    code: "CS101",
    teacher_name: "teacher01",
    member_count: 12,
    question_count: 5,
    created_at: "",
  },
];

beforeEach(() => {
  mocks.role = "teacher";
  mocks.identity_type = "undergraduate";
  mocks.assistantCourseIds = [];
  mocks.push.mockReset();
  mocks.fetchMyCourses.mockReset().mockResolvedValue(COURSES);
  mocks.fetchCourses.mockReset().mockResolvedValue({
    items: COURSES,
    total: COURSES.length,
    page: 1,
    page_size: 100,
  });
  mocks.createCourse.mockReset();
});

afterEach(cleanup);

describe("TeacherCourseList", () => {
  it("渲染我的课程，点课程卡进入课程管理，并可展开新建表单", async () => {
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByRole("link", { name: "数据结构" })).toBeTruthy());
    expect(screen.getByRole("link", { name: "数据结构" }).getAttribute("href")).toBe(
      "/teacher/courses/1",
    );
    expect(screen.getByText("12 成员")).toBeTruthy();
    expect(mocks.fetchMyCourses).toHaveBeenCalledWith();

    fireEvent.click(screen.getByRole("button", { name: "＋ 新建课程" }));
    expect(screen.getByPlaceholderText("例如：数据结构")).toBeTruthy();
    expect(screen.getByRole("button", { name: "创建课程" })).toBeTruthy();
  });

  it("管理员继承新建入口并读取全部课程", async () => {
    mocks.role = "admin";
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByRole("link", { name: "数据结构" })).toBeTruthy());
    expect(screen.getByRole("button", { name: "＋ 新建课程" })).toBeTruthy();
    expect(mocks.fetchMyCourses).toHaveBeenCalledWith(true);
  });

  it("认证助教只读课程列表，不显示新建与课程管理", async () => {
    mocks.role = "student";
    mocks.identity_type = "postgraduate";
    mocks.assistantCourseIds = [1];
    mocks.fetchCourses.mockResolvedValue({
      items: [...COURSES, { ...COURSES[0], id: 2, name: "操作系统", code: "CS102" }],
      total: 2,
      page: 1,
      page_size: 100,
    });
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByRole("link", { name: "数据结构" })).toBeTruthy());
    // 只显示已获批课程：列表里的其他课程被过滤掉
    expect(screen.queryByText("操作系统")).toBeNull();
    expect(screen.getByRole("link", { name: "数据结构" }).getAttribute("href")).toBe("/courses/1");
    expect(screen.getByText("课程列表")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "＋ 新建课程" })).toBeNull();
    expect(screen.queryByText("课程管理")).toBeNull();
    expect(mocks.fetchCourses).toHaveBeenCalledWith({ page: 1, page_size: 100 });
  });

  it("没有课程时给出空态与新建入口", async () => {
    mocks.fetchMyCourses.mockResolvedValue([]);
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByText("还没有你负责的课程")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "新建课程" }));
    expect(screen.getByPlaceholderText("例如：数据结构")).toBeTruthy();
  });

  it("非教师角色空列表时说明原因，并给「查看全部课程」入口", async () => {
    mocks.role = "student";
    mocks.fetchMyCourses.mockResolvedValue([]);
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByText("「我的课程」只显示你任教的课程")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "查看全部课程" }));
    expect(mocks.push).toHaveBeenCalledWith("/courses");
  });

  it("接口失败时给出错误态与重试", async () => {
    mocks.fetchMyCourses.mockRejectedValue(new Error("network down"));
    render(<TeacherCourseList />);

    await waitFor(() => expect(screen.getByText(/课程列表加载失败/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));
    await waitFor(() => expect(mocks.fetchMyCourses.mock.calls.length).toBeGreaterThan(1));
  });
});

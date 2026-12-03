import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  applyCourseAssistant: vi.fn(),
  fetchAllCourses: vi.fn(),
  loadMe: vi.fn(),
  session: {
    me: null as unknown,
    loadMe: null as unknown,
    assistantApplications: [] as unknown[],
  },
}));

vi.mock("@/api/courses", () => ({
  applyCourseAssistant: mocks.applyCourseAssistant,
  fetchAllCourses: mocks.fetchAllCourses,
}));

vi.mock("@/shared/stores/session-store", () => ({
  useSessionStore: (selector: (state: typeof mocks.session) => unknown) => selector(mocks.session),
}));

import type { UserMe } from "@/shared/types/auth";
import type { AssistantApplication } from "@/shared/types/course";

import { AssistantCertCard } from "./AssistantCertCard";

const MOCK_ME: UserMe = {
  id: 8,
  username: "student01",
  email: "student01@campus.edu",
  role: "student",
  status: "active",
  ban_reason: null,
  identity_type: "undergraduate",
  reputation_score: 10,
  bio: null,
  avatar_url: null,
  created_at: "2026-09-01T10:00:00+08:00",
};

function setMe(patch: Partial<UserMe>) {
  mocks.session.me = { ...MOCK_ME, ...patch };
}

function setApplications(items: AssistantApplication[]) {
  mocks.session.assistantApplications = items;
}

beforeEach(() => {
  mocks.applyCourseAssistant.mockReset().mockResolvedValue({});
  mocks.fetchAllCourses.mockReset().mockResolvedValue([
    { id: 3, name: "数据结构", code: "CS101", teacher_name: "张老师", member_count: 1, question_count: 0, created_at: "" },
    { id: 5, name: "操作系统", code: "CS102", teacher_name: "李老师", member_count: 1, question_count: 0, created_at: "" },
  ]);
  mocks.loadMe.mockReset().mockResolvedValue(undefined);
  mocks.session.loadMe = mocks.loadMe;
  setMe({});
  setApplications([]);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("AssistantCertCard", () => {
  it("选择课程提交申请，成功后 Toast + 刷新登录态", async () => {
    render(<AssistantCertCard />);

    const select = (await screen.findByLabelText("申请课程")) as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBe(3));
    // 可申请课程由服务端排除 pending/approved，并分页取全，不再依赖首屏 100 条
    expect(mocks.fetchAllCourses).toHaveBeenCalledWith({ assistant_scope: "available" });
    fireEvent.change(select, { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "申请该课程" }));

    await waitFor(() => expect(mocks.applyCourseAssistant).toHaveBeenCalledWith(3));
    expect(await screen.findByText("申请已提交，等待课程教师审核")).toBeTruthy();
    expect(mocks.loadMe).toHaveBeenCalled();
  });

  it("pending 课程不可重复申请", async () => {
    setApplications([
      { course_id: 3, course_name: "数据结构", status: "pending", applied_at: "", reviewed_at: null },
    ]);
    render(<AssistantCertCard />);

    expect(await screen.findByText("数据结构")).toBeTruthy();
    expect(screen.getByText("审核中")).toBeTruthy();
    const select = screen.getByLabelText("申请课程") as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBe(2));
    expect(Array.from(select.options).some((option) => option.value === "3")).toBe(false);
  });

  it("approved 展示已通过", async () => {
    setApplications([
      { course_id: 3, course_name: "数据结构", status: "approved", applied_at: "", reviewed_at: null },
    ]);
    render(<AssistantCertCard />);

    expect(await screen.findByText("已通过")).toBeTruthy();
  });

  it("rejected 课程仍可重新申请", async () => {
    setApplications([
      { course_id: 3, course_name: "数据结构", status: "rejected", applied_at: "", reviewed_at: null },
    ]);
    render(<AssistantCertCard />);

    expect(await screen.findByText("已驳回")).toBeTruthy();
    const select = screen.getByLabelText("申请课程") as HTMLSelectElement;
    await waitFor(() => expect(select.options.length).toBe(3));
    expect(Array.from(select.options).some((option) => option.value === "3")).toBe(true);
  });

  it("教师不渲染助教申请入口", () => {
    setMe({ role: "teacher" });
    const { container } = render(<AssistantCertCard />);

    expect(container.textContent).toBe("");
  });
});

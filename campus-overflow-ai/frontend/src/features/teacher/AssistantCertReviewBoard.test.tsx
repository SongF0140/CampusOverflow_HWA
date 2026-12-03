import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  listAssistantApplications: vi.fn(),
  reviewCourseAssistant: vi.fn(),
}));

vi.mock("@/api/courses", () => ({
  listAssistantApplications: mocks.listAssistantApplications,
  reviewCourseAssistant: mocks.reviewCourseAssistant,
}));

import { AssistantCertReviewBoard } from "./AssistantCertReviewBoard";

const PENDING_ITEM = {
  course_id: 3,
  course_name: "数据结构",
  user_id: 8,
  username: "student01",
  status: "pending",
  applied_at: "2026-10-05T10:00:00+08:00",
};

function paged(items: unknown[], total = items.length) {
  return { items, total, page: 1, page_size: 20 };
}

beforeEach(() => {
  mocks.listAssistantApplications.mockReset().mockResolvedValue(paged([PENDING_ITEM]));
  mocks.reviewCourseAssistant.mockReset().mockResolvedValue({
    course_id: 3,
    course_name: "数据结构",
    user_id: 8,
    status: "approved",
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("AssistantCertReviewBoard", () => {
  it("默认拉待审核列表（status=pending），行高信息含申请人", async () => {
    render(<AssistantCertReviewBoard />);

    expect(await screen.findByText("student01")).toBeTruthy();
    expect(mocks.listAssistantApplications).toHaveBeenCalledWith({
      status: "pending",
      page: 1,
      page_size: 20,
    });
  });

  it("通过：二次确认后调 review(approve) 并刷新列表 + Toast", async () => {
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "通过" }));
    expect(await screen.findByText("通过该助教认证申请？")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "确认通过" }));

    await waitFor(() =>
      expect(mocks.reviewCourseAssistant).toHaveBeenCalledWith(3, 8, "approve", null),
    );
    expect(await screen.findByText("已通过助教认证")).toBeTruthy();
    // 初次加载 1 次 + 审核成功后 reload 1 次
    await waitFor(() => expect(mocks.listAssistantApplications).toHaveBeenCalledTimes(2));
  });

  it("驳回：二次确认（danger）后调 review(reject)", async () => {
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "驳回" }));
    fireEvent.click(await screen.findByRole("button", { name: "确认驳回" }));

    await waitFor(() =>
      expect(mocks.reviewCourseAssistant).toHaveBeenCalledWith(3, 8, "reject", null),
    );
    expect(await screen.findByText("已驳回该申请")).toBeTruthy();
  });

  it("审核意见可选：填写后随审核一起提交（≤200 字）", async () => {
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "驳回" }));
    const commentBox = (await screen.findByLabelText("审核意见（可选）")) as HTMLTextAreaElement;
    expect(commentBox.maxLength).toBe(200);
    fireEvent.change(commentBox, { target: { value: "  材料不完整  " } });
    fireEvent.click(screen.getByRole("button", { name: "确认驳回" }));

    await waitFor(() =>
      expect(mocks.reviewCourseAssistant).toHaveBeenCalledWith(3, 8, "reject", "材料不完整"),
    );
  });

  it("取消审核：不发请求，且再次打开时意见为空", async () => {
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "通过" }));
    fireEvent.change(await screen.findByLabelText("审核意见（可选）"), {
      target: { value: "先填一点" },
    });
    fireEvent.click(screen.getByRole("button", { name: "取消" }));

    expect(mocks.reviewCourseAssistant).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("审核意见（可选）")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "通过" }));
    expect((await screen.findByLabelText("审核意见（可选）") as HTMLTextAreaElement).value).toBe("");
  });

  // 评审 P2：审核请求不可取消——提交期间必须锁死所有关闭路径，否则能再开另一条申请并发提交
  it("提交进行中锁死关闭路径，重复点击只发一次请求", async () => {
    let resolveReview: (value: unknown) => void = () => {};
    mocks.reviewCourseAssistant.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveReview = resolve;
        }),
    );
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "通过" }));
    fireEvent.click(screen.getByRole("button", { name: "确认通过" }));
    await waitFor(() => expect(mocks.reviewCourseAssistant).toHaveBeenCalledTimes(1));

    // ① Escape 不关闭；② 遮罩点击不关闭；③ 取消按钮被禁用
    fireEvent.keyDown(document, { key: "Escape" });
    const panel = screen.getByRole("dialog");
    fireEvent.click(panel.parentElement as HTMLElement);
    const cancelButton = screen.getByRole("button", { name: "取消" }) as HTMLButtonElement;
    expect(cancelButton.disabled).toBe(true);
    fireEvent.click(cancelButton);
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByText("通过该助教认证申请？")).toBeTruthy();

    // ④ 提交中重复点确认，不会发第二个请求
    fireEvent.click(screen.getByRole("button", { name: "确认通过" }));
    expect(mocks.reviewCourseAssistant).toHaveBeenCalledTimes(1);

    // 请求返回后才允许关闭，并给出成功反馈
    resolveReview({ course_id: 3, course_name: "数据结构", user_id: 8, status: "approved" });
    expect(await screen.findByText("已通过助教认证")).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("切换到已通过 Tab：按状态重拉，且不再渲染审核按钮", async () => {
    mocks.listAssistantApplications.mockResolvedValue(
      paged([{ ...PENDING_ITEM, status: "approved" }]),
    );
    render(<AssistantCertReviewBoard />);

    fireEvent.click(await screen.findByRole("tab", { name: "已通过" }));

    await waitFor(() =>
      expect(mocks.listAssistantApplications).toHaveBeenLastCalledWith({
        status: "approved",
        page: 1,
        page_size: 20,
      }),
    );
    expect(screen.queryByRole("button", { name: "通过" })).toBeNull();
  });

  it("空态：说明为什么空", async () => {
    mocks.listAssistantApplications.mockResolvedValue(paged([]));
    render(<AssistantCertReviewBoard />);

    expect(await screen.findByText("暂无待审核申请")).toBeTruthy();
  });

  it("拉取失败：中文错误 + 重试重新请求", async () => {
    mocks.listAssistantApplications.mockRejectedValueOnce(new Error("网络异常"));
    render(<AssistantCertReviewBoard />);

    expect(await screen.findByText("网络异常")).toBeTruthy();
    mocks.listAssistantApplications.mockResolvedValue(paged([PENDING_ITEM]));
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));

    expect(await screen.findByText("student01")).toBeTruthy();
  });
});

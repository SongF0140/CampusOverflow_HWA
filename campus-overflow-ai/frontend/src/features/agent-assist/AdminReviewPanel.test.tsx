import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ fetchModerationCases: vi.fn() }));

vi.mock("@/api/governance", () => ({
  fetchModerationCases: mocks.fetchModerationCases,
}));

import { AdminReviewPanel } from "./AdminReviewPanel";

const CASE = {
  id: 9,
  target_type: "user",
  target_id: 5,
  risk_level: "high",
  source: "agent",
  reason: "多次辱骂用户",
  snapshot: null,
  status: "pending",
  resolution: null,
  resolved_by: null,
  resolved_at: null,
  manager_feedback: null,
  agent_decision: null,
  decision_source: null,
  decision_trace: null,
  trace_id: "trace-9",
  agent_run_id: "run-9",
  created_at: "2026-12-01T10:00:00+08:00",
  updated_at: "2026-12-01T10:00:00+08:00",
};

beforeEach(() => {
  mocks.fetchModerationCases.mockReset().mockResolvedValue({
    items: [CASE],
    total: 1,
    page: 1,
    page_size: 8,
  });
});

afterEach(cleanup);

describe("AdminReviewPanel", () => {
  it("按钮和拖拽使用同一分析提示，且只回调预填", async () => {
    const onUseCase = vi.fn();
    render(<AdminReviewPanel onUseCase={onUseCase} />);

    expect(await screen.findByText(/审核工单 #9/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "交给 AI 分析" }));
    expect(onUseCase).toHaveBeenCalledOnce();
    const prompt = onUseCase.mock.calls[0][0] as string;
    expect(prompt).toContain("工单 #9");
    expect(prompt).toContain("用户 #5");
    expect(prompt).toContain("多次辱骂用户");
    expect(prompt).toContain("不要直接执行");

    const setData = vi.fn();
    const card = screen.getByText(/审核工单 #9/).closest("[draggable]");
    expect(card).not.toBeNull();
    fireEvent.dragStart(card!, {
      dataTransfer: {
        setData,
        effectAllowed: "copy",
      },
    });
    expect(setData).toHaveBeenCalledWith("text/plain", prompt);
    expect(onUseCase).toHaveBeenCalledOnce();
  });

  it("加载失败显示错误态并支持重试，不影响其它区域", async () => {
    mocks.fetchModerationCases.mockRejectedValueOnce(new Error("工单接口不可用"));
    render(<AdminReviewPanel onUseCase={vi.fn()} />);

    expect(await screen.findByText("待审核工单加载失败")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });

  it("无工单时显示空态", async () => {
    mocks.fetchModerationCases.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 8,
    });
    render(<AdminReviewPanel onUseCase={vi.fn()} />);

    expect(await screen.findByText("暂无待审核工单")).toBeInTheDocument();
  });
});

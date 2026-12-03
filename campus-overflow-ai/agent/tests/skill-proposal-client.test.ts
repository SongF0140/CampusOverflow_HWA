import { describe, expect, it, vi } from "vitest";

import { createInternalClient } from "../src/internal-client";
import { asTraceId } from "../src/types";

describe("Skill 提案内部客户端", () => {
  it("使用服务级内部路径与蛇形请求体", async () => {
    const fetchImpl = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({
        code: 200,
        data: { id: 42, status: "draft", current_version: null },
        message: "ok",
      }));
    const client = createInternalClient({
      baseUrl: "http://backend.test",
      token: "service-token",
      fetchImpl,
    });
    const proposal = {
      name: "moderation_scan 成功路径 · run-1234",
      task_type: "moderation_scan",
      course_id: 7,
      source_run_id: "run-12345678",
      content: {
        conditions: ["任务类型：moderation_scan"],
        steps: ["s1：调用 fetchModerationTarget"],
        tips: [],
        checks: [],
        max_tokens: 1500,
      },
    };

    await expect(client.createSkillProposal!(proposal, asTraceId("proposal-trace")))
      .resolves.toEqual({ skillId: 42 });
    expect(fetchImpl).toHaveBeenCalledOnce();
    expect(String(fetchImpl.mock.calls[0][0])).toContain("/internal/agent/skills/proposals");
    const init = fetchImpl.mock.calls[0][1];
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual(proposal);
    expect(new Headers(init?.headers).get("x-service-token")).toBe("service-token");
    expect(new Headers(init?.headers).get("x-trace-id")).toBe("proposal-trace");
  });
});

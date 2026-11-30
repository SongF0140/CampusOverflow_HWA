import { describe, expect, it, vi } from "vitest";
import { MockLanguageModelV4 } from "ai/test";

import { createApp } from "../src/app";
import type { UserInternalClient } from "../src/internal-client";
import { auditStub } from "./helpers/audit-stub";
import { chatStreamStub } from "./helpers/chat-stream-stub";
import { approvedReview } from "./helpers/review-response";

const usage = {
  inputTokens: { total: 0, noCache: 0, cacheRead: 0, cacheWrite: 0 },
  outputTokens: { total: 0, text: 0, reasoning: 0 },
};

const model = () => {
  let calls = 0;
  return new MockLanguageModelV4({
    doGenerate: async options => approvedReview(options) ?? ({
      content: [{ type: "text", text: JSON.stringify(calls++ === 0
        ? { steps: [{ stepId: "s1", objective: "读取词表", toolName: "fetchTags", args: { limit: 5 } }] }
        : { tags: [{ name: "并发", reason: "题目讨论线程", confidence: 0.8 }] }) }],
      finishReason: { unified: "stop", raw: undefined },
      usage,
      warnings: [],
    }),
  });
};

const client = (createSkillProposal: ReturnType<typeof vi.fn>): UserInternalClient =>
  chatStreamStub().apply({
    audit: auditStub(),
    resolvePrincipal: async () => Object.freeze({
      user_id: 3, role: "student", status: "active",
      identity_type: "undergraduate", assistant_cert_status: "none",
    }),
    searchCourses: async () => [],
    searchQuestions: async () => [],
    fetchTags: async () => [{ id: 5, name: "并发", type: "tech" }],
    fetchModerationTarget: async () => {
      throw new Error("本用例不读取正文");
    },
    createSkillProposal,
  });

const request = (app: ReturnType<typeof createApp>) => app.request("/agent/tasks/suggest_tags", {
  method: "POST",
  headers: { authorization: "Bearer user", "x-trace-id": "trace-skill-proposal" },
  body: JSON.stringify({
    questionTitle: "线程调度",
    questionBody: "请解释调度策略",
    courseId: 7,
  }),
});

describe("成功任务生成 skill 提案", () => {
  it("在审计终态成功后提交 draft，且不包含问题原文", async () => {
    const createSkillProposal = vi.fn(async () => ({ skillId: 42 }));
    const app = createApp({ getModel: model, createClient: () => client(createSkillProposal) });

    const response = await request(app);
    expect(response.status).toBe(200);
    expect(createSkillProposal).toHaveBeenCalledOnce();
    const proposal = createSkillProposal.mock.calls[0][0];
    expect(proposal).toMatchObject({
      task_type: "suggest_tags",
      course_id: 7,
      source_run_id: expect.any(String),
      content: { steps: ["s1：调用 fetchTags"] },
    });
    expect(JSON.stringify(proposal)).not.toContain("线程调度");
    expect(JSON.stringify(proposal)).not.toContain("调度策略");
    expect(createSkillProposal.mock.calls[0][1]).toBe("trace-skill-proposal");
  });

  it("提案写入失败不影响已完成任务结果", async () => {
    const createSkillProposal = vi.fn(async () => {
      throw new Error("backend unavailable");
    });
    const app = createApp({ getModel: model, createClient: () => client(createSkillProposal) });

    const response = await request(app);
    expect(response.status).toBe(200);
    expect(await response.json()).toMatchObject({ code: 200, message: "ok" });
    expect(createSkillProposal).toHaveBeenCalledOnce();
  });
});

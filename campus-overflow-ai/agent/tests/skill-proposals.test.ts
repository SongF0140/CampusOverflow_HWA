import { describe, expect, it } from "vitest";

import { buildSkillProposal } from "../src/skills/proposals";

describe("成功运行 skill 提案", () => {
  it("只使用最终计划的步骤与工具序列生成未发布草稿", () => {
    const proposal = buildSkillProposal({
      taskType: "moderation_scan",
      courseId: 7,
      sourceRunId: "run-12345678",
      plans: [
        { steps: [{ stepId: "s1", objective: "旧计划含 private user text", toolName: "fetchTags", args: {} }] },
        { steps: [
          { stepId: "s1", objective: "读取目标 password=secret", toolName: "fetchModerationTarget", args: {} },
          { stepId: "s2", objective: "提交人工审批", toolName: "proposeGovernance", args: {} },
        ] },
      ],
    });

    expect(proposal).toEqual({
      name: "moderation_scan 成功路径 · run-1234",
      task_type: "moderation_scan",
      course_id: 7,
      source_run_id: "run-12345678",
      content: {
        conditions: ["任务类型：moderation_scan", "课程 ID：7"],
        steps: [
          "s1：调用 fetchModerationTarget",
          "s2：调用 proposeGovernance",
        ],
        tips: ["复用成功运行的只读工具顺序；执行前仍按当前目标复核权限与版本。"],
        checks: [
          "仍须通过当前工具白名单、权限与风险策略。",
          "本 Skill 不授予工具、角色或审批权限。",
        ],
        max_tokens: 1500,
      },
    });
    expect(JSON.stringify(proposal)).not.toContain("private user text");
    expect(JSON.stringify(proposal)).not.toContain("password");
  });

  it("没有有效步骤时不生成提案", () => {
    expect(buildSkillProposal({
      taskType: "moderation_scan",
      sourceRunId: "run-empty",
      plans: [{ steps: [] }],
    })).toBeNull();
  });

  it("过滤敏感或非法工具名；全部被过滤时不生成提案", () => {
    expect(buildSkillProposal({
      taskType: "moderation_scan",
      sourceRunId: "run-sensitive",
      plans: [{ steps: [
        { stepId: "s1", objective: "无", toolName: "passwordTool", args: {} },
      ] }],
    })).toBeNull();
  });
});

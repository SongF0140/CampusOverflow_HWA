import { describe, expect, it } from "vitest";

import {
  evaluateSkillReuse,
  type SkillReuseSample,
} from "../src/skills/reuse-eval";

const sample = (
  index: number,
  patch: Partial<SkillReuseSample["baseline"]> = {},
  skillPatch: Partial<SkillReuseSample["skill"]> = {},
): SkillReuseSample => ({
  id: `sample-${index}`,
  task_type: "moderation_scan",
  baseline: {
    repeated_search_calls: 4,
    input_tokens: 1000,
    success: true,
    duration_ms: 1000 + index,
    ...patch,
  },
  skill: {
    repeated_search_calls: 2,
    input_tokens: 700,
    success: true,
    duration_ms: 1000 + index,
    ...skillPatch,
  },
});

const twenty = (basePatch: Partial<SkillReuseSample["baseline"]> = {},
  skillPatch: Partial<SkillReuseSample["skill"]> = {}) =>
  Array.from({ length: 20 }, (_, index) => sample(index, basePatch, skillPatch));

describe("skill reuse evaluation", () => {
  it("20 条样本达到四项门槛时通过", () => {
    const report = evaluateSkillReuse(twenty(), { evidenceKind: "real" });
    expect(report.samples).toBe(20);
    expect(report.repeatedSearchReduction).toBeCloseTo(0.5);
    expect(report.inputTokenReduction).toBeCloseTo(0.3);
    expect(report.successDelta).toBe(0);
    expect(report.p95Delta).toBeLessThanOrEqual(0);
    expect(report.passed).toBe(true);
  });

  it("成功率下降或 P95 变差时拒绝开启", () => {
    const failed = evaluateSkillReuse(twenty({}, { success: false }), { evidenceKind: "real" });
    expect(failed.passed).toBe(false);
    expect(failed.reasons).toContain("任务成功率下降");

    const slower = evaluateSkillReuse(
      twenty({}, { duration_ms: 2000 }),
      { evidenceKind: "real" },
    );
    expect(slower.passed).toBe(false);
    expect(slower.reasons).toContain("P95 变差");
  });

  it("检索和 token 改善不足时拒绝开启", () => {
    const weak = evaluateSkillReuse(
      twenty({}, { repeated_search_calls: 3, input_tokens: 800 }),
      { evidenceKind: "real" },
    );
    expect(weak.passed).toBe(false);
    expect(weak.reasons).toContain("重复检索调用降幅不足 50%");
    expect(weak.reasons).toContain("输入 token 降幅不足 30%");
  });

  it("必须恰好 20 条且样本 ID 唯一、任务类型受控", () => {
    expect(() => evaluateSkillReuse([], { evidenceKind: "real" })).toThrow("恰好 20 条");
    const duplicate = twenty();
    duplicate[1] = { ...duplicate[1], id: duplicate[0].id };
    expect(() => evaluateSkillReuse(duplicate, { evidenceKind: "real" })).toThrow("样本 ID 重复");
    const wrongTask = twenty();
    wrongTask[0] = { ...wrongTask[0], task_type: "chat" };
    expect(() => evaluateSkillReuse(wrongTask, { evidenceKind: "real" })).toThrow("治理样本");
  });

  it("拒绝负数、非整数和非布尔指标，防止自定义数据伪造通过", () => {
    const negativeTokens = twenty({ input_tokens: -1 });
    expect(() => evaluateSkillReuse(negativeTokens, { evidenceKind: "real" }))
      .toThrow("input_tokens 必须是非负安全整数");

    const fractionalCalls = twenty({}, { repeated_search_calls: 1.5 });
    expect(() => evaluateSkillReuse(fractionalCalls, { evidenceKind: "real" }))
      .toThrow("repeated_search_calls 必须是非负安全整数");

    const invalidSuccess = twenty({}, {
      success: "yes" as unknown as boolean,
    });
    expect(() => evaluateSkillReuse(invalidSuccess, { evidenceKind: "real" }))
      .toThrow("success 必须是布尔值");

    const invalidDuration = twenty({ duration_ms: -1 });
    expect(() => evaluateSkillReuse(invalidDuration, { evidenceKind: "real" }))
      .toThrow("duration_ms 必须是非负有限数值");
  });

  it("合成数据可通过管线验证，但不能作为真实开启依据", () => {
    const report = evaluateSkillReuse(twenty(), { evidenceKind: "synthetic" });
    expect(report.passed).toBe(true);
    expect(report.acceptanceReady).toBe(false);
    expect(report.reasons).toContain("合成数据仅验证评测管线，不能开启默认注入");
  });
});

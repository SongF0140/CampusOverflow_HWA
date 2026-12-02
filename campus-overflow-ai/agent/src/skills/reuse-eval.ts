export interface SkillReuseMeasurement {
  repeated_search_calls: number;
  input_tokens: number;
  success: boolean;
  duration_ms: number;
}

export interface SkillReuseSample {
  id: string;
  task_type: "moderation_scan" | "moderation_patrol";
  baseline: SkillReuseMeasurement;
  skill: SkillReuseMeasurement;
}

export interface SkillReuseReport {
  samples: number;
  evidenceKind: "real" | "synthetic";
  repeatedSearchReduction: number;
  inputTokenReduction: number;
  baselineSuccessRate: number;
  skillSuccessRate: number;
  successDelta: number;
  baselineP95: number;
  skillP95: number;
  p95Delta: number;
  passed: boolean;
  acceptanceReady: boolean;
  reasons: string[];
}

const percentile = (values: readonly number[], ratio: number): number => {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((left, right) => left - right);
  return sorted[Math.min(sorted.length - 1, Math.ceil(sorted.length * ratio) - 1)];
};

const total = (
  samples: readonly SkillReuseSample[],
  mode: "baseline" | "skill",
  field: "repeated_search_calls" | "input_tokens",
): number => samples.reduce((sum, item) => sum + item[mode][field], 0);

const reduction = (before: number, after: number): number =>
  before === 0 ? (after === 0 ? 0 : -1) : (before - after) / before;

const successRate = (
  samples: readonly SkillReuseSample[],
  mode: "baseline" | "skill",
): number => samples.filter(item => item[mode].success).length / samples.length;

const validateMeasurement = (
  measurement: SkillReuseMeasurement,
  label: string,
): void => {
  if (!measurement || typeof measurement !== "object") {
    throw new Error(`${label} 必须是对象`);
  }
  if (!Number.isSafeInteger(measurement.repeated_search_calls)
    || measurement.repeated_search_calls < 0) {
    throw new Error(`${label}.repeated_search_calls 必须是非负安全整数`);
  }
  if (!Number.isSafeInteger(measurement.input_tokens) || measurement.input_tokens < 0) {
    throw new Error(`${label}.input_tokens 必须是非负安全整数`);
  }
  if (typeof measurement.success !== "boolean") {
    throw new Error(`${label}.success 必须是布尔值`);
  }
  if (!Number.isFinite(measurement.duration_ms) || measurement.duration_ms < 0) {
    throw new Error(`${label}.duration_ms 必须是非负有限数值`);
  }
};

export const evaluateSkillReuse = (
  samples: readonly SkillReuseSample[],
  options: { evidenceKind: "real" | "synthetic" },
): SkillReuseReport => {
  if (samples.length !== 20) throw new Error("治理样本必须恰好 20 条");
  for (const item of samples) {
    if (!item || typeof item !== "object" || typeof item.id !== "string" || !item.id.trim()) {
      throw new Error("样本必须包含非空字符串 ID");
    }
    validateMeasurement(item.baseline, `${item.id}.baseline`);
    validateMeasurement(item.skill, `${item.id}.skill`);
  }
  if (new Set(samples.map(item => item.id)).size !== samples.length) {
    throw new Error("样本 ID 重复");
  }
  if (samples.some(item => item.task_type !== "moderation_scan"
    && item.task_type !== "moderation_patrol")) {
    throw new Error("仅接受治理样本任务");
  }

  const baselineSearch = total(samples, "baseline", "repeated_search_calls");
  const skillSearch = total(samples, "skill", "repeated_search_calls");
  const baselineTokens = total(samples, "baseline", "input_tokens");
  const skillTokens = total(samples, "skill", "input_tokens");
  const repeatedSearchReduction = reduction(baselineSearch, skillSearch);
  const inputTokenReduction = reduction(baselineTokens, skillTokens);
  const baselineSuccessRate = successRate(samples, "baseline");
  const skillSuccessRate = successRate(samples, "skill");
  const successDelta = skillSuccessRate - baselineSuccessRate;
  const baselineP95 = percentile(samples.map(item => item.baseline.duration_ms), 0.95);
  const skillP95 = percentile(samples.map(item => item.skill.duration_ms), 0.95);
  const p95Delta = skillP95 - baselineP95;
  const reasons: string[] = [];

  if (repeatedSearchReduction < 0.5) reasons.push("重复检索调用降幅不足 50%");
  if (inputTokenReduction < 0.3) reasons.push("输入 token 降幅不足 30%");
  if (successDelta < 0) reasons.push("任务成功率下降");
  if (p95Delta > 0) reasons.push("P95 变差");
  if (options.evidenceKind === "synthetic") {
    reasons.push("合成数据仅验证评测管线，不能开启默认注入");
  }
  const thresholdPassed = repeatedSearchReduction >= 0.5
    && inputTokenReduction >= 0.3
    && successDelta >= 0
    && p95Delta <= 0;

  return {
    samples: samples.length,
    evidenceKind: options.evidenceKind,
    repeatedSearchReduction,
    inputTokenReduction,
    baselineSuccessRate,
    skillSuccessRate,
    successDelta,
    baselineP95,
    skillP95,
    p95Delta,
    passed: thresholdPassed,
    acceptanceReady: thresholdPassed && options.evidenceKind === "real",
    reasons,
  };
};

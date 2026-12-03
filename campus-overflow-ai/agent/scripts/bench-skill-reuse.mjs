/**
 * T-22F Skill 复用门槛判定。
 * 默认只运行 synthetic pipeline fixture；--require-real 会拒绝未标注为真实的结果。
 * 真实数据必须来自固定 20 条人工标注治理样本，并由外部 A/B 执行器采集指标。
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { evaluateSkillReuse } from "../src/skills/reuse-eval.ts";

const args = process.argv.slice(2);
const requireReal = args.includes("--require-real");
const datasetIndex = args.indexOf("--dataset");
const datasetArg = datasetIndex >= 0 ? args[datasetIndex + 1] : undefined;
if (datasetIndex >= 0 && (!datasetArg || datasetArg.startsWith("--"))) {
  throw new Error("--dataset 后必须提供评测文件路径");
}
const datasetUrl = datasetArg
  ? pathToFileURL(resolve(datasetArg))
  : new URL("../eval/skill-reuse-fixture.json", import.meta.url);

const parsed = JSON.parse(readFileSync(datasetUrl, "utf8"));
if (!parsed || !Array.isArray(parsed.samples)
  || (parsed.evidence_kind !== "real" && parsed.evidence_kind !== "synthetic")) {
  throw new Error("评测数据必须包含 samples 与 evidence_kind=real|synthetic");
}

const report = evaluateSkillReuse(parsed.samples, {
  evidenceKind: parsed.evidence_kind,
});
console.log(`Skill 复用评测：${report.samples} 条样本（${report.evidenceKind}）`);
console.log(`重复检索降幅：${(report.repeatedSearchReduction * 100).toFixed(1)}%（门槛 50%）`);
console.log(`输入 token 降幅：${(report.inputTokenReduction * 100).toFixed(1)}%（门槛 30%）`);
console.log(`成功率：${(report.baselineSuccessRate * 100).toFixed(1)}% → ${(report.skillSuccessRate * 100).toFixed(1)}%`);
console.log(`P95：${report.baselineP95.toFixed(1)}ms → ${report.skillP95.toFixed(1)}ms`);
console.log(`门槛通过：${report.passed ? "是" : "否"}`);
for (const reason of report.reasons) console.log(`- ${reason}`);

if (!report.passed || (requireReal && !report.acceptanceReady)) {
  process.exitCode = 1;
}

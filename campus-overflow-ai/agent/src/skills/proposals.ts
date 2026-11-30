// T-22D：成功运行结束后生成待发布 skill 草稿。
// 只使用任务类型、课程、最终计划步骤 ID 与工具名；不使用 objective、参数或用户原文。
import type { PlanList } from "../types/plan.js";

const TASK_TYPE_PATTERN = /^[A-Za-z][A-Za-z0-9_]{0,39}$/;
const TOOL_NAME_PATTERN = /^[A-Za-z][A-Za-z0-9_]{0,49}$/;
const STEP_ID_PATTERN = /^s\d+$/;
const SENSITIVE_KEYWORDS = [
  "password", "passwd", "pwd", "token", "secret", "api_key", "apikey",
  "access_key", "cookie", "authorization", "credential", "private_key",
  "密码", "口令", "密钥", "凭证",
] as const;

export interface SkillProposal {
  name: string;
  task_type: string;
  course_id: number | null;
  source_run_id: string;
  content: {
    conditions: string[];
    steps: string[];
    tips: string[];
    checks: string[];
    max_tokens: number;
  };
}

const sensitive = (value: string): boolean => {
  const lowered = value.toLowerCase();
  return SENSITIVE_KEYWORDS.some(keyword => lowered.includes(keyword));
};

/**
 * 从最终成功计划的纯结构字段生成提案。返回 null 表示没有可沉淀的步骤，
 * 不伪造通用 Skill，也不把模型 objective/args 写入共享知识。
 */
export const buildSkillProposal = (input: {
  taskType: string;
  sourceRunId: string;
  courseId?: number;
  plans: readonly PlanList[];
}): SkillProposal | null => {
  const taskType = input.taskType.trim();
  const sourceRunId = input.sourceRunId.trim();
  if (!TASK_TYPE_PATTERN.test(taskType) || !sourceRunId || sourceRunId.length > 64
    || sensitive(taskType) || sensitive(sourceRunId)) return null;

  const finalPlan = input.plans.at(-1);
  if (!finalPlan || finalPlan.steps.length === 0) return null;
  const steps = finalPlan.steps.flatMap(step => {
    if (!STEP_ID_PATTERN.test(step.stepId) || !TOOL_NAME_PATTERN.test(step.toolName)
      || sensitive(step.stepId) || sensitive(step.toolName)) return [];
    return [`${step.stepId}：调用 ${step.toolName}`];
  });
  if (steps.length === 0) return null;

  const courseId = typeof input.courseId === "number"
    && Number.isInteger(input.courseId) && input.courseId > 0
    ? input.courseId
    : null;
  return {
    name: `${taskType} 成功路径 · ${sourceRunId.slice(0, 8)}`,
    task_type: taskType,
    course_id: courseId,
    source_run_id: sourceRunId,
    content: {
      conditions: courseId === null
        ? [`任务类型：${taskType}`]
        : [`任务类型：${taskType}`, `课程 ID：${courseId}`],
      steps,
      tips: ["复用成功运行的只读工具顺序；执行前仍按当前目标复核权限与版本。"],
      checks: [
        "仍须通过当前工具白名单、权限与风险策略。",
        "本 Skill 不授予工具、角色或审批权限。",
      ],
      max_tokens: 1500,
    },
  };
};

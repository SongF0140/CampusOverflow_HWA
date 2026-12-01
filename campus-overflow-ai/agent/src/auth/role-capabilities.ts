import type { AgentPrincipal } from "./principal.js";

/** 各端继承同一公共只读能力；注册、主规则和任务范围还须进一步取交集。 */
export const COMMON_READ_TOOLS = [
  "searchCourses", "searchQuestions", "fetchTags", "fetchKnowledgeTree", "fetchModerationTarget",
  "listKnowledgeCards", "fetchKnowledgeCard", "fetchKnowledgeBody", "searchKnowledge",
  "fetchMainMemory", "fetchCertifiedAnswer", "searchWeb", "readWebPage",
] as const;

const TEACHER_ACTIONS = ["proposeClassMembership", "readClassMembershipResult", "proposeTeachingExperience"];
const ROLE_ACTIONS: Record<AgentPrincipal["role"], readonly string[]> = {
  student: [], teacher: TEACHER_ACTIONS,
  admin: [...TEACHER_ACTIONS, "proposeGovernance", "readGovernanceResult"],
};

/** 角色能力上限；主规则可收窄，但不能扩大固定角色权限。 */
export const roleActionNames = (role: AgentPrincipal["role"]): readonly string[] => ROLE_ACTIONS[role];

/**
 * 计划与审计共用的工具清单：人工只改这一份，后端 plan_tools.json 由
 * scripts/export-plan-tools.mjs 生成，禁止在 schema 再手写第二份枚举。
 */
export const PLAN_TOOL_NAMES: readonly string[] = Array.from(new Set([
  ...COMMON_READ_TOOLS,
  ...Object.values(ROLE_ACTIONS).flat(),
])).sort();

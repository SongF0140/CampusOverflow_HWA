import { USER_ROLE, type UserRole } from "@/shared/constants/domain";

// 服务端准入策略：入参必须是后端 /api/users/me 验签后返回的身份，不能来自 JWT payload。
export type AccessDecision = "allow" | "login" | "forbidden";

interface IdentityLike {
  role: UserRole;
}

/** 管理端：仅 admin；未登录去登录页，其他角色去 403。 */
export function decideAdminAccess(me: IdentityLike | null): AccessDecision {
  if (!me) return "login";
  return me.role === USER_ROLE.admin ? "allow" : "forbidden";
}

/**
 * 教师域：管理员不得进入；未登录去登录页。
 * 教师放行；学生是否放行由页面级 TeacherGuard 依据认证助教能力位与具体路径细分。
 */
export function decideTeacherAccess(me: IdentityLike | null): AccessDecision {
  if (!me) return "login";
  return me.role === USER_ROLE.admin ? "forbidden" : "allow";
}

/** 登录后按角色落地：管理员 → 治理总览，教师 → 教师工作台，其余 → 问题广场。 */
export function homePathForRole(role: UserRole): string {
  if (role === USER_ROLE.admin) return "/admin";
  if (role === USER_ROLE.teacher) return "/teacher";
  return "/";
}

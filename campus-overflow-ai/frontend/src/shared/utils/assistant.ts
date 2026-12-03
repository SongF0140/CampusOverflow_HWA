import {
  IDENTITY_TYPE,
  USER_ROLE,
  type IdentityType,
  type UserRole,
} from "@/shared/constants/domain";

/**
 * 助教能力判定（US-20 / E-12 / R-005）。
 *
 * 与后端一致：学生角色 + 研究生身份 + 至少一门课程 approved。
 * 是否对某门课程有权限用 canAssistCourse；真正权限仍由后端 service 校验。
 */
export function isGraduateAssistant(
  user: { role: UserRole; identity_type: IdentityType },
  assistantCourseIds: readonly number[] = [],
): boolean {
  return (
    user.role === USER_ROLE.student &&
    user.identity_type === IDENTITY_TYPE.postgraduate &&
    assistantCourseIds.length > 0
  );
}

/** 当前用户是否获批指定课程的助教（问题详情"推荐"按钮等按课程入口）。 */
export function canAssistCourse(
  assistantCourseIds: readonly number[] = [],
  courseId: number,
): boolean {
  return assistantCourseIds.includes(courseId);
}

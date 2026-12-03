import type { QuestionListParams, QuestionListResult } from "@/shared/types/question";
import type { CertStatus } from "@/shared/constants/domain";
import type { Paged } from "@/shared/types/common";
import type {
  AssistantApplication,
  AssistantInboxItem,
  CourseDetail,
  CourseListItem,
  CourseListResult,
  CourseMemberListResult,
  ManagedCourse,
} from "@/shared/types/course";

import { apiFetch, apiFetchWithMessage, buildQuery } from "./client";

/** 课程列表（GET /api/courses）：可选参数缺省不出现在查询串 */
export function listCourses(
  params: {
    page?: number;
    page_size?: number;
    keyword?: string;
    semester?: string;
    mine?: boolean;
    assistant_scope?: "approved" | "available";
  } = {},
) {
  return apiFetch<CourseListResult>(
    `/courses${buildQuery({
      page: params.page,
      page_size: params.page_size,
      keyword: params.keyword?.trim() || undefined,
      semester: params.semester?.trim() || undefined,
      mine: params.mine,
      assistant_scope: params.assistant_scope,
    })}`,
  );
}

export function fetchCourses(
  params: {
    page?: number;
    page_size?: number;
    keyword?: string;
    semester?: string;
    mine?: boolean;
    assistant_scope?: "approved" | "available";
  } = {},
) {
  return listCourses(params);
}

/** 按筛选逐页拉全量课程（助教已获批 / 可申请课程），避免首屏 100 条截断 */
export async function fetchAllCourses(
  params: {
    keyword?: string;
    semester?: string;
    mine?: boolean;
    assistant_scope?: "approved" | "available";
  } = {},
): Promise<CourseListItem[]> {
  const items: CourseListItem[] = [];
  let page = 1;
  let total = Number.POSITIVE_INFINITY;
  while (items.length < total) {
    const result = await fetchCourses({ ...params, page, page_size: 100 });
    total = result.total;
    items.push(...result.items);
    if (result.items.length === 0) break;
    page += 1;
  }
  return items;
}

export function fetchCourseDetail(id: number) {
  return apiFetch<CourseDetail>(`/courses/${id}`);
}

/**
 * 新建课程（POST /api/courses，教师与管理员）：编码全局唯一，创建者自动成为负责教师。
 * 用 WithMessage 版本拿到后端的中文提示（如「课程编码已存在」）。
 * 表单空值以 null 传入（与 CourseFormValues 一致，后端 Optional 字段接受 None）。
 */
export function createCourse(input: {
  name: string;
  code: string;
  description?: string | null;
  semester?: string | null;
}) {
  return apiFetchWithMessage<ManagedCourse>("/courses", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

/**
 * 编辑课程（PATCH /api/courses/{id}）：仅负责教师与管理员（后端 E-06）。
 * 接口契约只接受 name / description / semester —— **课程编码不可改**。
 */
export function updateCourse(
  id: number,
  input: { name?: string; description?: string | null; semester?: string | null },
) {
  return apiFetchWithMessage<ManagedCourse>(`/courses/${id}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

/**
 * 默认按JWT对应用户的mine过滤；管理员教学管理传includeAll读取全站课程，逐页获取。
 */
export async function fetchMyCourses(includeAll = false): Promise<CourseListItem[]> {
  const mine: CourseListItem[] = [];
  let page = 1;
  let scanned = 0;
  let total = Number.POSITIVE_INFINITY;
  while (scanned < total) {
    const result = await fetchCourses({ page, page_size: 100, mine: includeAll ? undefined : true });
    total = result.total;
    scanned += result.items.length;
    mine.push(...result.items);
    if (result.items.length === 0) break;
    page += 1;
  }
  return mine;
}

/** 加入课程（POST /api/courses/{id}/join）：后端仅允许学生角色，重复加入返回 400 */
export function joinCourse(id: number) {
  return apiFetch<{ joined: boolean }>(`/courses/${id}/join`, { method: "POST" });
}

/** 退出课程（DELETE /api/courses/{id}/members/me）：仅本人可退出，未加入返回 400 */
export function leaveCourse(id: number) {
  return apiFetch<{ joined: boolean }>(`/courses/${id}/members/me`, { method: "DELETE" });
}

/** 课程成员列表（GET /api/courses/{id}/members）：仅负责教师与管理员可查（后端 E-06） */
export function fetchCourseMembers(
  id: number,
  params: { page?: number; page_size?: number } = {},
) {
  const query = new URLSearchParams();
  query.set("page", String(params.page ?? 1));
  query.set("page_size", String(params.page_size ?? 20));
  return apiFetch<CourseMemberListResult>(`/courses/${id}/members?${query.toString()}`);
}

/** 课程成员列表的历史命名别名（= fetchCourseMembers） */
export function listCourseMembers(
  id: number,
  params: { page?: number; page_size?: number } = {},
) {
  return fetchCourseMembers(id, params);
}

/**
 * 课程内问题列表：固定资源路径，调用方不能覆盖course_id。
 */
export function listCourseQuestions(courseId: number, params: QuestionListParams = {}) {
  return apiFetch<QuestionListResult>(
    `/courses/${courseId}/questions${buildQuery({ ...params, course_id: undefined })}`,
  );
}


// ---------- 课程级助教（R-005） ----------

/** 学生为某门课程申请助教认证（POST /api/courses/{course_id}/assistant-applications） */
export function applyCourseAssistant(courseId: number) {
  return apiFetchWithMessage<AssistantApplication>(
    `/courses/${courseId}/assistant-applications`,
    { method: "POST" },
  );
}

/** 我自己提交过的课程助教申请（GET /api/courses/assistant-applications/mine） */
export function fetchMyAssistantApplications() {
  return apiFetch<{ items: AssistantApplication[] }>("/courses/assistant-applications/mine");
}

/** 教师收件箱：本人负责课程的申请；管理员返回全部课程（GET /api/courses/assistant-applications/inbox） */
export function listAssistantApplications(
  params: { status?: CertStatus; page?: number; page_size?: number } = {},
) {
  return apiFetch<Paged<AssistantInboxItem>>(
    `/courses/assistant-applications/inbox${buildQuery(params)}`,
  );
}

/** 课程负责教师或管理员审核助教申请（POST /api/courses/{course_id}/assistant-applications/{user_id}/review） */
export function reviewCourseAssistant(
  courseId: number,
  userId: number,
  action: "approve" | "reject",
  comment?: string | null,
) {
  return apiFetchWithMessage<AssistantApplication>(
    `/courses/${courseId}/assistant-applications/${userId}/review`,
    { method: "POST", body: JSON.stringify({ action, comment: comment ?? null }) },
  );
}

import type { CertStatus } from "@/shared/constants/domain";

import type { QuestionListItem } from "./question";
import type { TagListItem } from "./tag";

// 课程类型：字段对齐 courses/schemas.py（蛇形）
export interface CourseListItem {
  id: number;
  name: string;
  code: string;
  teacher_name: string;
  member_count: number;
  question_count: number;
  joined?: boolean;
  created_at: string;
}

export interface CourseListResult {
  items: CourseListItem[];
  total: number;
  page: number;
  page_size: number;
}

/** 课程列表条目的历史命名别名（= CourseListItem） */
export type Course = CourseListItem;

/** 课程列表查询参数（GET /api/courses）：分页 + keyword（名称/编码模糊）+ semester 精确 */
export interface CourseListParams {
  page?: number;
  page_size?: number;
  keyword?: string;
  semester?: string;
  mine?: boolean;
}

/** 教师端/管理端课程记录的历史命名别名（= ManagedCourse） */
export type CourseRecord = ManagedCourse;

/** 教师端课程（POST / PATCH /api/courses 返回 CourseResponse，含 teacher_id） */
export interface ManagedCourse {
  id: number;
  name: string;
  code: string;
  description: string | null;
  semester: string | null;
  teacher_id: number;
  created_at: string;
  updated_at: string;
}

export interface CourseActiveUser {
  user_id: number;
  username: string;
  activity_count: number;
}

/** 课程成员（GET /api/courses/{id}/members，courses/schemas.py MemberItemResponse） */
export interface CourseMember {
  user_id: number;
  username: string;
  joined_at: string;
}

export interface CourseMemberListResult {
  items: CourseMember[];
  total: number;
  page: number;
  page_size: number;
}

/** 课程四聚合区块（discovery/schemas.py CourseAggregates） */
export interface CourseAggregates {
  hot_questions: QuestionListItem[];
  frequent_questions: QuestionListItem[];
  tags: TagListItem[];
  active_users: CourseActiveUser[];
}

/** 学生本人的课程助教申请（GET /api/courses/assistant-applications/mine，R-005） */
export interface AssistantApplication {
  course_id: number;
  course_name: string;
  status: CertStatus;
  applied_at: string;
  reviewed_at: string | null;
}

/** 教师收件箱中的课程助教申请（GET /api/courses/assistant-applications） */
export interface AssistantInboxItem {
  course_id: number;
  course_name: string;
  user_id: number;
  username: string;
  status: CertStatus;
  applied_at: string;
}

/** 课程详情（GET /api/courses/{id}）：前端用它取课程名做面包屑，joined 判断加入状态 */
export interface CourseDetail {
  id: number;
  name: string;
  code: string;
  description: string | null;
  semester: string | null;
  teacher_name: string;
  joined: boolean;
  is_owner?: boolean;
  can_post?: boolean;
  aggregates: CourseAggregates;
  created_at: string;
}

"use client";

import { create } from "zustand";

import { login as loginApi, logout as logoutApi } from "@/api/auth";
import { fetchMyAssistantApplications } from "@/api/courses";
import { getMe } from "@/api/users";
import { CERT_STATUS } from "@/shared/constants/domain";
import type { UserMe, UserRole } from "@/shared/types/auth";
import type { AssistantApplication } from "@/shared/types/course";

// 登录态三态：loading 首次探测中 / authed 已登录 / guest 未登录或凭证失效
type SessionStatus = "loading" | "authed" | "guest";

interface SessionState {
  me: UserMe | null;
  status: SessionStatus;
  // 课程级助教能力（R-005）：本人申请与 approved 课程 id，登录态刷新时一并更新
  assistantApplications: AssistantApplication[];
  assistantCourseIds: number[];
  // 探测登录态：成功 → authed；401（未登录/过期）及其他错误 → guest，由调用方决定是否跳登录页
  loadMe: () => Promise<void>;
  signIn: (account: string, password: string) => Promise<UserMe>;
  // 退出：调 BFF 合成的登出接口清 Cookie，再清本地状态（幂等）
  logout: () => Promise<void>;
}

/** 拉取本人课程助教申请；失败按"无获批课程"处理，不能阻断登录。 */
async function loadAssistantApplications(): Promise<{
  applications: AssistantApplication[];
  courseIds: number[];
}> {
  try {
    const { items } = await fetchMyAssistantApplications();
    return {
      applications: items,
      courseIds: items
        .filter((item) => item.status === CERT_STATUS.approved)
        .map((item) => item.course_id),
    };
  } catch {
    return { applications: [], courseIds: [] };
  }
}

// 登录态只放在内存：真实凭证在 HttpOnly Cookie 里，前端读不到也不需要读
export const useSessionStore = create<SessionState>((set, get) => ({
  me: null,
  status: "loading",
  assistantApplications: [],
  assistantCourseIds: [],
  loadMe: async () => {
    // 已有登录态时静默刷新：若退回 loading，按 status 卸载子页面的守卫（TeacherGuard）会
    // 与子页面自身的 loadMe() 互相触发，导致子页面反复重挂 + 无限请求
    if (!get().me) set({ status: "loading" });
    try {
      const me = await getMe();
      const { applications, courseIds } = await loadAssistantApplications();
      set({
        me,
        status: "authed",
        assistantApplications: applications,
        assistantCourseIds: courseIds,
      });
    } catch {
      set({
        me: null,
        status: "guest",
        assistantApplications: [],
        assistantCourseIds: [],
      });
    }
  },
  signIn: async (account, password) => {
    const result = await loginApi({ account, password });
    const { applications, courseIds } = await loadAssistantApplications();
    set({
      me: result.user,
      status: "authed",
      assistantApplications: applications,
      assistantCourseIds: courseIds,
    });
    return result.user;
  },
  logout: async () => {
    try {
      await logoutApi();
    } finally {
      set({
        me: null,
        status: "guest",
        assistantApplications: [],
        assistantCourseIds: [],
      });
    }
  },
}));

// 登录后按角色落地：管理员 → 治理总览，教师 → 教师工作台，其余 → 问题广场
export function homePathFor(role: UserRole): string {
  if (role === "admin") return "/admin";
  if (role === "teacher") return "/teacher";
  return "/";
}

"use client";

import { useEffect } from "react";
import { usePathname } from "next/navigation";

import { ForbiddenNotice, LoadingSkeleton } from "@/shared/components";
import { USER_ROLE } from "@/shared/constants/domain";
import { useSessionStore } from "@/shared/stores/session-store";
import { isGraduateAssistant } from "@/shared/utils/assistant";

// 认证助教只进入工作台、课程与教学助手；治理与认证审核仍仅教师可见。
function assistantCanAccess(pathname: string): boolean {
  const path = pathname.replace(/\/+$/, "") || "/";
  return (
    path === "/teacher" ||
    path === "/teacher/courses" ||
    path === "/teacher/assistant"
  );
}

/**
 * 教师端页面级角色守卫（页面控件级设计说明 §1.2 + §3.6）：/teacher/** 仅「教师 + 认证研究生助教」可进。
 * 管理员不继承教师页面入口；认证助教只放行工作台、课程与教学助手三个范围。
 * 其他角色展示无权限页，且**不渲染子页面**（因此不会发出任何请求）。
 */
export function TeacherGuard({ children }: { children: React.ReactNode }) {
  const me = useSessionStore((state) => state.me);
  const status = useSessionStore((state) => state.status);
  const loadMe = useSessionStore((state) => state.loadMe);
  const assistantCourseIds = useSessionStore((state) => state.assistantCourseIds);
  const pathname = usePathname();

  useEffect(() => {
    void loadMe();
  }, [loadMe]);

  if (status === "loading") {
    return (
      <div className="mx-auto w-full max-w-[1200px] px-6 py-10">
        <LoadingSkeleton variant="detail" count={3} />
      </div>
    );
  }

  const allowed =
    !!me &&
    (me.role === USER_ROLE.teacher ||
      (isGraduateAssistant(me, assistantCourseIds) && assistantCanAccess(pathname)));

  if (!allowed) return <ForbiddenNotice />;

  return <>{children}</>;
}

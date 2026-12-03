"use client";

import Link from "next/link";

import { useSessionStore } from "@/shared/stores/session-store";
import { isGraduateAssistant } from "@/shared/utils/assistant";

// 只有认证研究生助教是“学生身份进入教师壳”，才提供返回学生端；教师不是学生，不显示该入口。
export function TeacherBackLink() {
  const me = useSessionStore((state) => state.me);
  const assistantCourseIds = useSessionStore((state) => state.assistantCourseIds);

  if (!me || !isGraduateAssistant(me, assistantCourseIds)) return null;

  return (
    <>
      <Link
        href="/"
        className="co-focusable shrink-0 rounded-md px-2 py-1.5 text-[13px] text-ink-muted transition-colors duration-150 ease-standard hover:bg-panel hover:text-ink"
      >
        ← 返回学生端
      </Link>
      <span aria-hidden="true" className="h-4 w-px shrink-0 bg-line" />
    </>
  );
}

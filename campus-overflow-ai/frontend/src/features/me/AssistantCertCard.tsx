"use client";

import { useState } from "react";

import { applyCourseAssistant, fetchAllCourses } from "@/api/courses";
import { Button, Select, Toast, type ToastTone } from "@/shared/components";
import { CERT_STATUS, USER_ROLE, type CertStatus } from "@/shared/constants/domain";
import { toErrorMessage, useAsyncData } from "@/shared/hooks/useAsyncData";
import { useSessionStore } from "@/shared/stores/session-store";

/**
 * 课程级助教认证申请入口（US-20 / Q-07 / R-005）。
 * 申请时选择课程；通过后仅在该课程获得助教能力。pending/approved 的课程不可重复申请，
 * 被驳回的课程可重新提交。
 */
const STATUS_VIEW: Record<CertStatus, { label: string; className: string }> = {
  none: { label: "未申请", className: "bg-panel text-ink-muted" },
  pending: { label: "审核中", className: "bg-warning-soft text-warning-ink" },
  approved: { label: "已通过", className: "bg-success-soft text-success-ink" },
  rejected: { label: "已驳回", className: "bg-danger-soft text-danger-ink" },
};

export function AssistantCertCard() {
  const me = useSessionStore((state) => state.me);
  const applications = useSessionStore((state) => state.assistantApplications);
  const loadMe = useSessionStore((state) => state.loadMe);
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [toast, setToast] = useState<{ tone: ToastTone; message: string } | null>(null);

  // 可申请课程：服务端排除 pending/approved 并分页取全，避免首屏 100 条截断（R-005）
  const courses = useAsyncData(
    () => fetchAllCourses({ assistant_scope: "available" }),
    [me?.id ?? 0],
  );

  // 仅学生可申请（后端 require_roles("student") 同样限定）
  if (!me || me.role !== USER_ROLE.student) return null;

  // pending/approved 的课程已锁定，不能重复申请
  const lockedCourseIds = new Set(
    applications
      .filter(
        (item) =>
          item.status === CERT_STATUS.pending || item.status === CERT_STATUS.approved,
      )
      .map((item) => item.course_id),
  );
  const courseOptions = (courses.data ?? [])
    .filter((course) => !lockedCourseIds.has(course.id))
    .map((course) => ({ value: String(course.id), label: `${course.name}（${course.code}）` }));
  const options = [
    {
      value: "",
      label: courseOptions.length > 0 ? "请选择课程" : "暂无可申请课程",
    },
    ...courseOptions,
  ];

  async function handleApply(): Promise<void> {
    const courseId = Number(selectedCourseId);
    if (!courseId || isSubmitting) return;
    setIsSubmitting(true);
    try {
      await applyCourseAssistant(courseId);
      setToast({ tone: "success", message: "申请已提交，等待课程教师审核" });
      setSelectedCourseId("");
      await loadMe();
    } catch (caught) {
      setToast({ tone: "error", message: toErrorMessage(caught) });
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="rounded-lg border border-line bg-canvas p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-[16px] font-semibold text-ink">助教认证</h2>
        <span className="text-[12px] text-ink-subtle">按课程授予</span>
      </div>
      <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
        选择课程提交认证申请；通过后仅在该课程获得助教能力（认证优质回答、标记推荐回答）。
        同一课程审核期间或通过后不可重复申请，被驳回后可重新申请。
      </p>

      {applications.length > 0 ? (
        <ul className="mt-3 flex flex-col divide-y divide-line rounded-md border border-line">
          {applications.map((item) => {
            const view = STATUS_VIEW[item.status];
            return (
              <li
                key={item.course_id}
                className="flex items-center justify-between gap-3 px-3 py-2"
              >
                <span className="min-w-0 truncate text-[13px] text-ink">{item.course_name}</span>
                <span
                  className={`inline-flex shrink-0 items-center rounded-sm px-2 py-0.5 text-[12px] font-medium ${view.className}`}
                >
                  {view.label}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}

      {toast ? (
        <div className="mt-3">
          <Toast tone={toast.tone} message={toast.message} onClose={() => setToast(null)} />
        </div>
      ) : null}

      <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
        <Select
          label="申请课程"
          value={selectedCourseId}
          onChange={(event) => setSelectedCourseId(event.target.value)}
          options={options}
          disabled={courses.isLoading || courseOptions.length === 0}
          hint={
            courseOptions.length === 0
              ? "暂无可申请的课程（可能已全部提交或等待审核）。"
              : undefined
          }
        />
        <Button
          onClick={() => void handleApply()}
          isLoading={isSubmitting}
          disabled={!selectedCourseId || isSubmitting}
        >
          申请该课程
        </Button>
      </div>
      {courses.error !== null ? (
        <p className="mt-2 text-[12px] text-danger-ink">课程列表加载失败：{courses.error}</p>
      ) : null}
    </section>
  );
}

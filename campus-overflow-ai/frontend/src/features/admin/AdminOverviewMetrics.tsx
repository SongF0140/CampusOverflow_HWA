"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { fetchAdminOverview } from "@/api/governance";
import type { AdminOverview } from "@/shared/types/governance";

const METRIC_CARD_CLASS =
  "co-focusable flex items-center justify-between rounded-lg border border-line bg-canvas p-4 transition-colors duration-150 ease-standard hover:border-brand-line";

interface Metric {
  key: keyof AdminOverview;
  label: string;
  href: string;
}

const METRICS: Metric[] = [
  { key: "users", label: "注册用户", href: "/admin/users" },
  { key: "today_questions", label: "今日新增问题", href: "/" },
  { key: "pending_cases", label: "待审工单", href: "/admin/moderation/cases" },
  { key: "agent_proposed_cases", label: "待审批", href: "/admin/moderation/approvals" },
  { key: "pending_appeals", label: "申诉待处理", href: "/admin/moderation/appeals" },
];

// 治理总览指标（§4.1）：5 个计数由后端一次聚合返回；失败时统一显示 "-"，不伪造。
export function AdminOverviewMetrics() {
  const [values, setValues] = useState<Partial<Record<keyof AdminOverview, string>>>({});

  useEffect(() => {
    let cancelled = false;

    fetchAdminOverview()
      .then((overview) => {
        if (cancelled) return;
        const next: Partial<Record<keyof AdminOverview, string>> = {};
        for (const metric of METRICS) next[metric.key] = String(overview[metric.key]);
        setValues(next);
      })
      .catch(() => {
        if (cancelled) return;
        const next: Partial<Record<keyof AdminOverview, string>> = {};
        for (const metric of METRICS) next[metric.key] = "-";
        setValues(next);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="grid grid-cols-2 gap-4 md:grid-cols-3 min-[1025px]:grid-cols-5">
      {METRICS.map((metric) => (
        <Link key={metric.key} href={metric.href} className={METRIC_CARD_CLASS}>
          <span className="flex items-baseline gap-3">
            <span className="text-[28px] font-semibold leading-none text-ink">
              {values[metric.key] ?? "-"}
            </span>
            <span className="text-[14px] text-ink-muted">{metric.label}</span>
          </span>
          <span aria-hidden="true" className="text-[16px] text-ink-subtle">
            →
          </span>
        </Link>
      ))}
    </div>
  );
}

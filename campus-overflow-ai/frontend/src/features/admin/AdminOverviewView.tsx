import Link from "next/link";

import { EmptyState } from "@/shared/components";

import { AdminOverviewMetrics } from "./AdminOverviewMetrics";

// 快捷入口卡（§4.1）：均对应已开放路由
const QUICK_ENTRIES = [
  { label: "用户治理", description: "检索用户、封禁与解禁", href: "/admin/users" },
  { label: "课程治理", description: "查看与管理全站课程", href: "/admin/courses" },
  { label: "审核队列", description: "处理人工举报与 AI 发起的工单", href: "/admin/moderation/cases" },
  { label: "审批中心", description: "确认或驳回处置工单", href: "/admin/moderation/approvals" },
  { label: "Agent Loop 治理", description: "查看治理闭环、dry-run 与隔离沙箱", href: "/admin/agent" },
  { label: "MCP 调用审计", description: "检索外部 MCP 调用与拒绝记录", href: "/admin/agent/mcp" },
  { label: "外部 MCP 接入", description: "查看脱敏配置与高风险调用入口", href: "/admin/agent/mcp/upstream" },
  { label: "工作流 Skill", description: "编辑、发布、启停与回滚治理路径", href: "/admin/agent/skills" },
  { label: "运行设置", description: "控制计划内只读步骤并行", href: "/admin/agent/settings" },
  { label: "Agent 运行", description: "查看运行记录与调用链", href: "/admin?panel=runs" },
];

// 治理总览（页面控件级设计说明 §4.1）：指标卡一行×5 + 左快捷入口 + 右最近事件流
// 登录与管理员守卫由 src/proxy.ts 服务端完成
export function AdminOverviewView() {
  return (
    <div className="flex flex-col gap-5">
      <h2 className="text-[22px] font-semibold text-ink">治理总览</h2>

      <AdminOverviewMetrics />

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-2">
        <section className="flex flex-col gap-3 rounded-lg border border-line bg-canvas p-4">
          <h3 className="text-[16px] font-semibold text-ink">快捷入口</h3>
          <ul className="flex flex-col gap-2">
            {QUICK_ENTRIES.map((entry) => (
              <li key={entry.href}>
                <Link
                  href={entry.href}
                  className="co-focusable flex items-center justify-between gap-3 rounded-md border border-line bg-canvas px-4 py-3 transition-colors duration-150 ease-standard hover:border-brand-line"
                >
                  <span className="flex flex-col gap-0.5">
                    <span className="text-[14px] font-medium text-ink">{entry.label}</span>
                    <span className="text-[12px] text-ink-subtle">{entry.description}</span>
                  </span>
                  <span aria-hidden="true" className="text-[16px] text-ink-subtle">
                    →
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-3 rounded-lg border border-line bg-canvas p-4">
          <h3 className="text-[16px] font-semibold text-ink">最近事件</h3>
          {/* TODO(接口差异)：后端无审计事件读接口，接入后渲染封禁/解禁/处置/申诉时间线（含操作者与 trace id 摘要） */}
          <EmptyState
            title="暂无治理事件"
            description="接入审计日志后，这里将展示封禁、解禁、处置与申诉动作的时间线。"
          />
        </section>
      </div>
    </div>
  );
}

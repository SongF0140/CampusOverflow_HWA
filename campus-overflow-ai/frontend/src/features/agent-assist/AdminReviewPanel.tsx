"use client";

import { fetchModerationCases } from "@/api/governance";
import { EmptyState, ErrorState, LoadingSkeleton } from "@/shared/components";
import { useAsyncData } from "@/shared/hooks/useAsyncData";
import type { ModerationCaseListItem } from "@/shared/types/governance";

const TARGET_LABELS: Record<string, string> = {
  question: "问题",
  answer: "回答",
  comment: "评论",
  user: "用户",
  mcp_tool: "外部 MCP 工具",
};

export function reviewCasePrompt(item: ModerationCaseListItem): string {
  const target = TARGET_LABELS[item.target_type] ?? item.target_type;
  return `请分析审核工单 #${item.id}（${target} #${item.target_id}，风险 ${item.risk_level}）：${item.reason}。请给出处置建议、依据和风险；不要直接执行。`;
}

export function AdminReviewPanel({
  onUseCase,
}: {
  onUseCase: (prompt: string) => void;
}) {
  const state = useAsyncData(
    () => fetchModerationCases({ status: "pending", page: 1, page_size: 8 }),
    [],
  );
  const items = state.data?.items ?? [];

  return (
    <section aria-labelledby="admin-review-title" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 id="admin-review-title" className="text-[15px] font-semibold text-ink">待审核工单</h2>
        {state.data ? <span className="text-[11px] text-ink-subtle">{state.data.total} 条</span> : null}
      </div>
      <p className="text-[12px] leading-relaxed text-ink-subtle">
        拖入对话区或交给 AI 分析只会预填请求，不会执行处置。
      </p>
      {state.isLoading ? <LoadingSkeleton variant="list" count={2} /> : null}
      {state.error !== null ? (
        <ErrorState message="待审核工单加载失败" onRetry={state.reload} />
      ) : null}
      {!state.isLoading && state.error === null && items.length === 0 ? (
        <EmptyState title="暂无待审核工单" description="新工单会出现在这里。" />
      ) : null}
      {!state.isLoading && state.error === null && items.length > 0 ? (
        <ul className="flex max-h-[58vh] flex-col gap-2 overflow-y-auto">
          {items.map((item) => {
            const prompt = reviewCasePrompt(item);
            return (
              <li
                key={item.id}
                data-review-case-id={item.id}
                draggable
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = "copy";
                  event.dataTransfer.setData("text/plain", prompt);
                }}
                className="cursor-grab rounded-md border border-line bg-panel p-3 active:cursor-grabbing"
              >
                <p className="text-[13px] font-medium text-ink">
                  审核工单 #{item.id} · {TARGET_LABELS[item.target_type] ?? item.target_type} #{item.target_id}
                </p>
                <p className="mt-1 line-clamp-3 text-[12px] leading-relaxed text-ink-muted">{item.reason}</p>
                <p className="mt-1 text-[11px] text-ink-subtle">风险 {item.risk_level}</p>
                <button
                  type="button"
                  className="co-focusable mt-2 text-[12px] font-medium text-brand hover:underline"
                  onClick={() => onUseCase(prompt)}
                >
                  交给 AI 分析
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

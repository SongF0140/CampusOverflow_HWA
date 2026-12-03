"use client";

// AI 课程助手（T-14 端到端接线）：学生端最小聊天入口。
// 请求经 api/agent-chat 封装自动携带当前账号的个人记忆（浏览器隔离），
// 回复经 SSE 流式增量展示；AI 回答仅作建议参考（C-01 口径文案）。
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { Button, ForbiddenNotice, MarkdownView } from "@/shared/components";
import { listMemoryEntries } from "@/shared/lib/browser-memory";
import { useSessionStore } from "@/shared/stores/session-store";
import { useBrowserChat } from "@/features/agent-chat/useBrowserChat";
import { useServerChat } from "@/features/agent-chat/useServerChat";
import type { SessionMessage } from "@/features/agent-chat/browser-sessions";
import { ServerSessionImport } from "@/features/agent-chat/ServerSessionImport";
import { LearningContextPicker, type LearningContext } from "@/features/agent-chat/LearningContextPicker";
import { AdminReviewPanel } from "./AdminReviewPanel";

const MESSAGE_MAX = 2000;

/** 浏览器会话与服务端会话共用的聊天视图契约（记忆通知仅浏览器会话提供） */
interface ChatFlow {
  sessions: Array<{ id: string; title: string; messages: SessionMessage[] }>;
  active: { id: string; title: string; messages: SessionMessage[] };
  sending: boolean;
  error: string | null;
  memoryNotice?: string | null;
  send: (message: string, learningContext?: { course_id?: number; trusted_tag_ids?: number[] }) => Promise<unknown>;
  newSession: () => void | Promise<void>;
  selectSession: (id: string) => void;
  clearSession: () => void | Promise<void>;
  deleteSession?: () => Promise<void>;
}

const subscribeHydration = () => () => undefined;

export type AssistantMode = "student" | "teacher" | "admin";

export function AssistantChatView({ mode }: { mode?: AssistantMode }) {
  const me = useSessionStore((state) => state.me);
  const hydrated = useSyncExternalStore(subscribeHydration, () => true, () => false);
  if (!hydrated) return <p>正在读取本地会话…</p>;
  if (!me) return <p>登录后使用 AI 课程助手。</p>;
  // 路由身份优先：/teacher/assistant 永远显示教学助手，/admin/agent/assistant 永远显示治理助手。
  // 仅靠 me.role 会让会话串号时管理端身份污染教师端标题与服务器会话分支。
  const effectiveMode: AssistantMode =
    mode ?? (me.role === "admin" ? "admin" : me.role === "teacher" ? "teacher" : "student");
  if (effectiveMode === "admin" && me.role !== "admin") return <ForbiddenNotice />;
  return effectiveMode === "admin" ? (
    <ServerChatWindow key={me.id} userId={me.id} mode={effectiveMode} />
  ) : (
    <BrowserChatWindow key={me.id} userId={me.id} mode={effectiveMode} />
  );
}

function BrowserChatWindow({ userId, mode }: { userId: number; mode: AssistantMode }) {
  return <ChatWindow userId={userId} mode={mode} flow={useBrowserChat(userId)} />;
}
function ServerChatWindow({ userId, mode }: { userId: number; mode: AssistantMode }) {
  return <ChatWindow userId={userId} mode={mode} flow={useServerChat(userId)} />;
}
function ChatWindow({ userId, mode, flow }: { userId: number; mode: AssistantMode; flow: ChatFlow }) {
  const { sessions, active, sending, error, memoryNotice, send, newSession, selectSession, clearSession } = flow;
  const messages = active.messages;
  const [draft, setDraft] = useState("");
  const [learningContext, setLearningContext] = useState<LearningContext>({});
  const listRef = useRef<HTMLOListElement>(null);
  const memoryCount = mode === "admin" ? 0 : listMemoryEntries(userId).length;

  // 新消息后滚动到底部
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages]);

  async function handleSend() {
    const message = draft.trim();
    if (!message || sending) return;
    setDraft("");
    await send(message, learningContext);
  }

  return (
    <div className="mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 py-6 sm:px-8">
      <div>
        <h1 className="text-[22px] font-semibold text-ink">{mode === "admin" ? "治理助手" : mode === "teacher" ? "教学助手" : "AI 课程助手"}</h1>
        <p className="mt-1 text-[12px] text-ink-subtle">
          回答由 AI 生成、仅作学习参考；{memoryCount > 0
            ? `已有你的 ${memoryCount} 条个人记忆，发送时按索引、摘要、详情逐层选择（在个人中心管理，AI 只读）`
            : "在个人中心保存个人记忆后，回答会参考你的偏好"}
          。
        </p>
      </div>

      <nav aria-label="会话列表" className="flex flex-wrap gap-2">
        <Button onClick={() => { newSession(); setDraft(""); setLearningContext({}); }}>＋ 新会话</Button>
        {sessions.map(session => <button key={session.id} type="button" aria-pressed={session.id === active.id}
          onClick={() => { selectSession(session.id); setDraft(""); setLearningContext({}); }}
          className="rounded border border-line px-3 py-2 text-sm text-ink">{session.title}</button>)}
        <button type="button" onClick={clearSession} className="rounded border border-line px-3 py-2 text-sm text-ink">清空当前会话</button>
      </nav>
      <p className="text-xs text-ink-subtle">{mode === "admin" ? "会话与个人记忆保存在服务器私人目录，和中台会话隔离。" : "会话保存在此浏览器，按账号隔离；新会话不复制旧历史。"}</p>
      {flow.deleteSession ? <button type="button" disabled={sending || !active.id} onClick={() => {
        if (window.confirm("删除当前服务器会话？删除后不能恢复。")) void flow.deleteSession?.();
      }} className="text-left text-sm text-red-600">删除当前会话</button> : null}
      {mode === "admin" ? <ServerSessionImport ownerId={userId} /> : null}
      <LearningContextPicker value={learningContext} onChange={setLearningContext} disabled={sending} canReport={mode === "student"} />

      <ol
        ref={listRef}
        aria-label="对话记录"
        className="flex max-h-[52vh] min-h-[220px] flex-col gap-3 overflow-y-auto rounded-lg border border-line bg-canvas p-4"
      >
        {messages.length === 0 ? (
          <li className="text-[13px] text-ink-subtle">
            输入课程问题开始对话，例如：帮我梳理死锁的四个必要条件。
          </li>
        ) : messages.map((message, index) => (
          <li
            key={index}
            className={`max-w-[85%] whitespace-pre-wrap rounded-md px-3 py-2 text-[13px] ${
              message.role === "user"
                ? "self-end bg-brand/10 text-ink"
                : "self-start border border-line-subtle bg-panel text-ink"
            }`}
          >
            {message.text === "" && message.role === "assistant" && sending ? "正在输入…"
              : message.role === "assistant" ? <MarkdownView content={message.text} /> : message.text}
          </li>
        ))}
      </ol>

      {error !== null ? (
        <p className="text-[13px] text-red-600" role="alert">{error}</p>
      ) : null}
    </div>
  );

  return (
    <div className={isAdmin
      ? "grid w-full gap-4 xl:grid-cols-[220px_minmax(0,1fr)_280px]"
      : "mx-auto flex w-full max-w-[860px] flex-col gap-4 px-4 py-6 sm:px-8"}>
      {isAdmin ? (
        <aside aria-label="会话列表" className="order-2 rounded-lg border border-line bg-canvas p-3 xl:order-1">
          <h2 className="mb-3 text-[15px] font-semibold text-ink">会话列表</h2>
          {sessionControls}
          <p className="mt-3 text-[12px] text-ink-subtle">会话与个人记忆保存在服务器私人目录，和中台会话隔离。</p>
          <ServerSessionImport ownerId={userId} />
        </aside>
      ) : null}

      <section className={`${isAdmin ? "order-1 xl:order-2 " : ""}flex min-w-0 flex-col gap-4 rounded-lg border border-line bg-canvas p-4`}>
        <div>
          <h1 className="text-[22px] font-semibold text-ink">
            {isAdmin ? "治理助手" : role === "teacher" ? "教学助手" : "AI 课程助手"}
          </h1>
          <p className="mt-1 text-[12px] text-ink-subtle">
            {isAdmin
              ? "回答由 AI 生成、仅作治理参考；右侧工单可交给 AI 分析，实际处置仍须人工审批。"
              : `回答由 AI 生成、仅作学习参考；${memoryCount > 0
                ? `已有你的 ${memoryCount} 条个人记忆，发送时按索引、摘要、详情逐层选择（在个人中心管理，AI 只读）`
                : "在个人中心保存个人记忆后，回答会参考你的偏好"}。`}
          </p>
        </div>

        {!isAdmin ? (
          <>
            <nav aria-label="会话列表">{sessionControls}</nav>
            <p className="text-xs text-ink-subtle">会话保存在此浏览器，按账号隔离；新会话不复制旧历史。</p>
            <LearningContextPicker value={learningContext} onChange={setLearningContext} disabled={sending} canReport={role === "student"} />
          </>
        ) : null}

        <h2 className="text-[15px] font-semibold text-ink">对话记录</h2>
        <ol
          ref={listRef}
          aria-label="对话记录"
          className="flex max-h-[52vh] min-h-[220px] flex-col gap-3 overflow-y-auto rounded-lg border border-line bg-panel p-4"
        >
          {messages.length === 0 ? (
            <li className="text-[13px] text-ink-subtle">
              {isAdmin ? "输入治理问题，或从右侧工单生成分析请求。" : "输入课程问题开始对话，例如：帮我梳理死锁的四个必要条件。"}
            </li>
          ) : messages.map((message, index) => (
            <li
              key={index}
              className={`max-w-[85%] whitespace-pre-wrap rounded-md px-3 py-2 text-[13px] ${
                message.role === "user"
                  ? "self-end bg-brand/10 text-ink"
                  : "self-start border border-line-subtle bg-canvas text-ink"
              }`}
            >
              {message.text === "" && message.role === "assistant" && sending ? "正在输入…"
                : message.role === "assistant" ? <MarkdownView content={message.text} /> : message.text}
            </li>
          ))}
        </ol>

        {error !== null ? (
          <p className="text-[13px] text-red-600" role="alert">{error}</p>
        ) : null}
        {memoryNotice ? (
          <p className="text-[12px] text-ink-subtle" role="status">{memoryNotice}</p>
        ) : null}

        <div className="flex gap-2">
          <textarea
            ref={inputRef}
            value={draft}
            onChange={(event) => setDraft(event.target.value.slice(0, MESSAGE_MAX))}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void handleSend();
              }
            }}
            placeholder={isAdmin ? "输入治理问题，或将右侧工单拖到这里（Enter 发送）" : "输入课程问题（Enter 发送，Shift+Enter 换行）"}
            rows={2}
            aria-label="消息输入"
            className="flex-1 resize-none rounded border border-line px-3 py-2 text-[13px]"
            disabled={sending}
            onDragOver={(event) => {
              if (event.dataTransfer.types.includes("text/plain")) event.preventDefault();
            }}
            onDrop={(event) => {
              event.preventDefault();
              const prompt = event.dataTransfer.getData("text/plain");
              if (prompt) prefillPrompt(prompt);
            }}
          />
          <Button onClick={() => void handleSend()} disabled={!draft.trim() || sending}>
            {sending ? "回答中…" : "发送"}
          </Button>
        </div>
      </section>

      {isAdmin ? (
        <aside aria-label="待审核工单" className="order-3 rounded-lg border border-line bg-canvas p-3">
          <AdminReviewPanel onUseCase={prefillPrompt} />
        </aside>
      ) : null}
    </div>
  );
}

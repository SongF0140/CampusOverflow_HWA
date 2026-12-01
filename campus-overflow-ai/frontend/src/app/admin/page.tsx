import { AdminOverviewView } from "@/features/admin/AdminOverviewView";
import { AdminAgentRunsView } from "@/features/admin/AdminAgentRunsView";
import { AssistantChatView } from "@/features/agent-assist/AssistantChatView";

// 治理总览（页面控件级设计说明 §4.1）：登录与管理员守卫由 src/proxy.ts 服务端完成
export default async function AdminPage({
  searchParams,
}: {
  searchParams: Promise<{ panel?: string }>;
}) {
  const { panel } = await searchParams;
  if (panel === "assistant") return <AssistantChatView />;
  if (panel === "runs") return <AdminAgentRunsView />;
  return <AdminOverviewView />;
}

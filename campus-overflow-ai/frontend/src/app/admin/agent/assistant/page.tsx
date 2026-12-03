import { redirect } from "next/navigation";

export const metadata = { title: "治理助手 · CampusOverflow" };
export default function AdminAssistantPage() { return <AssistantChatView mode="admin" />; }

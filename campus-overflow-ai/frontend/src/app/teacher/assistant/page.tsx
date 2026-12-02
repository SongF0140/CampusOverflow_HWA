import { AssistantChatView } from "@/features/agent-assist/AssistantChatView";

export const metadata = { title: "教学助手 · CampusOverflow" };
export default function TeacherAssistantPage() { return <AssistantChatView mode="teacher" />; }

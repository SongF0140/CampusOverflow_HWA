import { AssistantCertReviewBoard } from "@/features/teacher/AssistantCertReviewBoard";

// 管理端助教认证审核：管理员继承教师审核能力，入口从教师壳迁到 /admin。
export default function AdminAssistantCertificationsPage() {
  return <AssistantCertReviewBoard />;
}

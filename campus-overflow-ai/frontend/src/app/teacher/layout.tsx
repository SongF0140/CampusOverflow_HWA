import { redirect } from "next/navigation";

import { TeacherGuard } from "@/features/layout/TeacherGuard";
import { TeacherShell } from "@/features/layout/TeacherShell";
import { decideTeacherAccess } from "@/shared/utils/access-policy";
import { getServerMe } from "@/shared/utils/server-auth";

// 服务端先判定登录态并拦下管理员；教师 / 认证助教的具体可访问范围
// 仍由页面级 TeacherGuard 依据本人助教能力位与当前路径细分。
export default async function TeacherLayout({ children }: { children: React.ReactNode }) {
  const decision = decideTeacherAccess(await getServerMe());

  if (decision === "login") redirect("/auth/login?returnTo=%2Fteacher");
  if (decision === "forbidden") redirect("/403");

  return (
    <TeacherShell>
      <TeacherGuard>{children}</TeacherGuard>
    </TeacherShell>
  );
}

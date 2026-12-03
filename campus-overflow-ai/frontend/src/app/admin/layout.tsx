import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { AdminShell } from "@/features/layout/AdminShell";
import { decideAdminAccess } from "@/shared/utils/access-policy";
import { getServerMe } from "@/shared/utils/server-auth";

// 管理端准入在服务端判定：读取 HttpOnly Cookie 后调用后端 /api/users/me 验签。
// 边缘 proxy 只检查是否携带登录 Cookie，不再解码 JWT 角色，伪造 Cookie 无法获得管理端视图。
export default async function AdminLayout({ children }: { children: ReactNode }) {
  const decision = decideAdminAccess(await getServerMe());

  if (decision === "login") redirect("/auth/login?returnTo=%2Fadmin");
  if (decision === "forbidden") redirect("/403");

  return <AdminShell>{children}</AdminShell>;
}

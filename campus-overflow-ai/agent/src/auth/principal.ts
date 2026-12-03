import { z } from "zod";

/** 身份只取后端已验证数据；凭证不属于可交给模型或记录器的上下文。 */
export const AgentPrincipalSchema = z.object({
  user_id: z.number().int().positive(),
  role: z.enum(["student", "teacher", "admin"]),
  status: z.literal("active"),
  identity_type: z.enum(["undergraduate", "postgraduate"]),
  // 助教能力按课程授予（R-005）：只携带已获批课程 id，不提供账号级能力位
  assistant_course_ids: z.array(z.number().int().positive()),
}).readonly();

export type AgentPrincipal = z.infer<typeof AgentPrincipalSchema>;

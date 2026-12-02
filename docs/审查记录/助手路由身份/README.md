# 助手路由身份与会话角色解耦

- 日期：2026-12-02
- 范围：`campus-overflow-ai/frontend`
- 关联路由：`/teacher/assistant`、`/admin/agent/assistant`、`/assistant`
- 决策：ADR-016（助手路由身份与会话角色解耦）

## 设计依据

- 教师页面 `src/app/teacher/assistant/page.tsx` 明确是“教学助手”；管理页面 `src/app/admin/agent/assistant/page.tsx` 明确是“治理助手”。
- 原 `AssistantChatView` 用 `me.role` 决定标题和聊天分支：管理员会话进入教师页会显示“治理助手”，教师会话进入管理页会尝试服务器会话并报错。
- `TeacherGuard` 允许 `teacher` 与 `admin` 进入 `/teacher/**`，因此管理员访问教师助手页是合法路径；问题在于组件把“路由身份”交给了“会话角色”。（2026-12-02 ADR-017 后管理员不再进入教师域；本记录中的路由 `mode` 结论仍有效。）
- `/admin/**` 的入口权限仍由 `proxy.ts` 与 `guard.ts` 控制；真实后端权限由 FastAPI 强制，本次不改权限模型。

## 验证记录

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 助手视图测试 | `npm test -- src/features/agent-assist/AssistantChatView.test.tsx` | 9 passed |
| 前端 lint | `npm run lint` | 通过 |
| 生产构建 | `npm run build` | 通过 |

新增用例：

- 教师路由 + 管理员会话：只显示“教学助手”，不出现“治理助手”。
- 管理路由 + 教师会话：显示 403 无权限，不进入治理助手聊天。
- 原有学生助手、流式回复、错误态用例保持通过。

未验证：真实三端口浏览器手工走查；后端 `/governance/private-context` 的 403/404 提示仍以接口返回为准。

## 决策说明

- **采用路由模式**：`AssistantChatView` 增加可选 `mode="student" | "teacher" | "admin"`，三个页面显式传入；标题、聊天实现、记忆提示都按路由决定。
- **管理端加客户端兜底**：`mode="admin"` 且当前用户不是管理员时直接渲染 `ForbiddenNotice`，不再进入 `useServerChat` 后报“服务器会话暂不可用”。
- **保留 `mode` 可选**：未传时按 `me.role` 回退，兼容现有测试与潜在调用方；正式页面全部显式传入。
- **放弃方案**：
  - 继续只用 `me.role`：会话串号时会污染标题和服务器会话分支，正是本次问题。
  - 只依赖 `proxy.ts`：服务端 302 能挡住越权，但挡不住“管理员访问教师页显示治理助手”这种合法路径下的身份混淆。
  - 新增查询参数或改 URL：没有必要，路由本身已经能表达身份。
- **影响面**：教师助手页固定显示“教学助手”；管理助手页非管理员得到明确 403；不改变登录、Cookie 隔离和后端权限。

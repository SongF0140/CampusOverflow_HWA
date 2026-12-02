# 教师域准入收紧与管理端入口调整

- 日期：2026-12-02
- 范围：`campus-overflow-ai/frontend`
- 决策：ADR-017（教师域准入与管理员入口调整）

## 设计依据

- 用户确认矩阵：`/teacher/**` 只允许教师与认证研究生助教；管理员不再进入教师页；返回学生端只给认证助教；管理员教师业务入口迁到 `/admin`。
- 认证助教判定沿用 [assistant.ts](../../../campus-overflow-ai/frontend/src/shared/utils/assistant.ts#L19-L28)：学生角色 + 研究生身份 + 助教认证通过。
- 后端 `require_roles("teacher")` 继续让管理员继承教师接口权限，本次只调整页面入口，不改后端鉴权。
- 当前没有“助教-课程”绑定关系，因此助教课程页复用公开课程列表，只读并跳学生端课程详情；不开放课程管理接口。

## 验证记录

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 权限与课程列表相关测试 | `npm test -- src/features/layout/guard.test.ts src/features/layout/TeacherGuard.test.tsx src/features/layout/TeacherBackLink.test.tsx src/features/layout/AdminShell.test.tsx src/features/teacher/TeacherWorkspaceView.test.tsx src/features/teacher/TeacherCourseList.test.tsx` | 6 files / 54 passed |
| 前端 lint | `npm run lint` | 通过 |
| 生产构建 | `npm run build` | 通过，新增 `/admin/assistant-certifications` |

覆盖场景：

- 管理员访问 `/teacher/**` → `/403`；教师放行。
- 认证助教可进 `/teacher`、`/teacher/courses`、`/teacher/assistant`；不能进 `/teacher/moderation`、`/teacher/certify`、`/teacher/courses/[id]`。
- 返回学生端仅认证助教显示；教师、管理员、未认证研究生不显示。
- 管理侧栏不再指向 `/teacher/courses`，新增助教认证入口。
- 认证助教的课程页只读：无新建、无课程管理，链接到 `/courses/[id]`。

未验证：真实浏览器三角色手工走查；后端课程/认证接口在真实账号下的返回。

## 决策说明

- **边缘与页面双层守卫**：`proxy.ts` 直接拦截管理员进入 `/teacher/**`；`TeacherGuard` 再按路径限制认证助教，避免边缘侧拿不到能力位时越权。
- **返回学生端只给认证助教**：只有认证助教是“学生身份进入教师壳”；教师不是学生，不显示该入口。
- **管理员入口迁到 `/admin`**：课程管理继续用 `/admin/courses`；助教认证新增 `/admin/assistant-certifications`。后端 `require_roles("teacher")` 的管理员继承保持不变。
- **助教课程只读**：没有助教-课程关系，不能安全开放课程管理；先用公开课程列表只读展示，链接到学生端课程详情。
- **放弃方案**：
  - 继续让管理员进入教师壳：与用户确认的矩阵冲突。
  - 让认证助教进入全部 `/teacher/**`：越过能力边界，且治理/认证接口不对学生开放。
  - 直接开放 `/teacher/courses/[id]`：后端课程管理接口会 403，且没有助教-课程绑定。
- **遗留**：`/me`、`/notifications` 仍在 `(student)` 路由组，管理员/教师进入仍会套学生壳，单独排期。

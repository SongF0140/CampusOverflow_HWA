# 教师壳返回路径按角色分流

> 2026-12-02 后续：管理员不再进入教师壳，本文“管理员返回管理后台”的方案已被 ADR-017 取代；返回学生端仅对认证研究生助教显示。本文件保留为当时决策记录。


- 日期：2026-12-02
- 范围：`campus-overflow-ai/frontend`
- 问题：管理员从管理端「教学管理」进入 `/teacher/courses` 后，教师壳返回链接硬编码 `/`，只能回学生端，没有回 `/admin` 的路径。

## 设计依据

- [AdminSidebar.tsx](../../../campus-overflow-ai/frontend/src/features/layout/AdminSidebar.tsx#L18) 的「教学管理」保留指向 `/teacher/courses`；`/admin/courses` 已有「课程管理」，再指过去会重复入口。
- [TeacherGuard.tsx](../../../campus-overflow-ai/frontend/src/features/layout/TeacherGuard.tsx#L33) 允许教师与管理员进入 `/teacher/**`，所以管理员进入教师壳是合法路径。
- [TeacherShell.tsx](../../../campus-overflow-ai/frontend/src/features/layout/TeacherShell.tsx#L14-L16) 原返回链接是静态 `/`，不区分进入者角色。
- 第 1 条 `/me`、`/notifications` 路由组重构不在本次范围，单独排期。

## 验证记录

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 返回链接测试 | `npm test -- src/features/layout/TeacherBackLink.test.tsx` | 2 passed |
| 前端 lint | `npm run lint` | 通过 |
| 生产构建 | `npm run build` | 通过 |

覆盖场景：

- 教师进入教师壳：显示“← 返回学生端”，`href=/`。
- 管理员进入教师壳：显示“← 返回管理后台”，`href=/admin`。

未验证：真实浏览器中管理员从管理端点击「教学管理」再返回 `/admin` 的手工走查。

## 决策说明

- 新增客户端小组件 `TeacherBackLink`，按 `me.role` 决定返回文案与目标；`TeacherShell` 继续作为服务端外壳，不整体转成客户端组件。
- 保留「教学管理」跨壳入口：管理员确实需要教师侧课程管理，`/admin/courses` 不是同一能力；补上返回管理后台的路径即可消除死路。
- 放弃方案：
  - 把「教学管理」改成 `/admin/courses`：与现有「课程管理」重复，且丢失教师侧课程管理入口。
  - 重构 `(student)` 路由组：影响面大，属于第 1 条，单独走需求流程。
- 影响面：仅教师壳返回链接；教师原有行为不变，管理员多一条回管理后台的路径。

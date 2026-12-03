# 越权与性能审计（2026-12-02）

- 范围：`campus-overflow-ai/frontend`、`backend`、`agent`；只读审计，未改业务代码。
- 触发：所有者反馈“路由有越界行为、管理端响应缓慢、Agent 治理有点慢”。
- 结论：三条反馈均成立，但成因不同——越权集中在“边缘守卫/能力位资源范围”，管理端慢在“每请求往返 + 零缓存 + 大字段”，治理慢在“固定等待 + 串行”。

## 设计依据

- `AGENTS.md`：三角色 RBAC + 助教能力位、C-06 人工确认、C-05 内部白名单、分层与冒烟纪律。
- `docs/decisions/ADR-012`～`ADR-018`：连接池/worker、入口保护与读缓存、Cookie 端口隔离、教师域准入、助手路由身份。
- `specs/status.md`：1000 并发 P95 6.29s，瓶颈为数据库连接队列；管理端与治理链路未纳入既有压测口径。
- `z_SKILL/engineering/owner-engineering-playbook`：先证据后结论、安全必须阻断、能力位与路由身份分离。

## 验证记录

本次为静态核对，未运行测试、未发起 HTTP 复现；下列结论均已回到源码逐条确认：

| 结论 | 证据 |
| --- | --- |
| 助教能力位无课程边界 | `backend/app/modules/qa/service.py:454-478`（`is_assistant` 跳过 `ensure_can_certify`）、`:430-438`（推荐无课程校验）、`backend/app/core/permissions.py:120-132` |
| `/teacher/**` 边缘仅拦 admin | `frontend/src/features/layout/guard.ts:108-110`；`TeacherGuard.tsx:1,44-49` 为客户端守卫 |
| 角色来自未验签 JWT | `guard.ts:16-33`、`frontend/src/proxy.ts:20-30` |
| BFF 全路径代理 | `frontend/src/app/api/backend/[...path]/route.ts:81`；**但只转发 content-type/authorization/x-trace-id（`:104-107`），`X-Service-Token` 不经 BFF** |
| 服务 token 生产仍为默认值 | `backend/app/core/config.py:45,77-90`；`deploy/docker-compose.prod.yml` 未注入 |
| Agent BFF 透传 5xx | `frontend/src/app/api/agent/[...path]/route.ts:55-58` |
| 管理端每请求 3 次往返 | `backend/app/core/permissions.py:45` + 各列表 `count()` + 分页 |
| 用户搜索逐键请求 | `frontend/src/features/admin/AdminUsersView.tsx:60-67,119` |
| 工单列表带大字段 | `backend/app/modules/governance/schemas.py:452-475`；`repository.py:538-552` |
| 缺索引 | 迁移中无 `appeals.status`、`questions.created_at`、`users.role/status`、`moderation_cases.source` 索引 |
| 治理执行器固定等待 | `agent/src/scheduler/governance-executor.ts:22-32,46-55`；`approvals/continuation.ts:1` |
| 审批轮询 5s、动作串行 | `agent/src/workflows/governance.ts:50`；`loop/governance-workflow-loop.ts:50-57` |
| 读审批加行锁 | `backend/app/modules/governance/service_executions.py:139-149` |
| 认领 N+1 | `backend/app/modules/governance/service_execution_jobs.py:18-27` |
| 治理链路无阶段埋点/x-trace-id | `agent/src/workflows/governance-steps.ts:6-9,45-49`；`agent/src/workflow-client.ts:26-31` |

已运行的非回归检查：`install_skill.py --check`（skill 安装状态）；静态路由扫描（确认 courses/qa 命中项为 `Annotated` 依赖误报）。

未验证：真实账号 HTTP 复现、索引前后 `EXPLAIN`、治理链路实际耗时分布（缺埋点，无法测）。

## 决策说明

三条反馈均成立；本轮只读审计不改代码，修复顺序与定级如下，待所有者确认后进入实现。

### 已确认的修复优先级（待所有者拍板）

1. **助教课程边界**：`certify_answer`/`recommend_answer` 补课程成员校验。唯一可越权执行的接口。
2. **生产服务 token 门禁 + BFF 前缀白名单**：两处小改，堵默认凭证与全路径代理。
3. **Agent BFF 5xx 脱敏**：与 backend BFF 对齐。
4. **管理端**：补索引、用户搜索 debounce、工单列表瘦身、总览合并 + 短 TTL 缓存、principal 短 TTL 缓存。
5. **治理**：执行器 claim 循环并去掉成功后的 2s 固定等待；一轮动作先全部建单再并行等审批，轮询降到 1s；补阶段埋点与 `x-trace-id`。
6. **边缘守卫**：角色判断搬回服务端 layout（结构性改动，单独排期）。

### 放弃/降级

- **“BFF + 默认 token = 无登录读全站正文”不成立**：BFF 不转发 `X-Service-Token`，内部接口经 BFF 仍是 401。默认 token 的风险限缩为同主机进程/SSRF/未来头部转发变化，仍须修，但不按“已可利用”定级。
- 不在本期改为全异步数据库或加大连接池（ADR-012/014 已验证无效）。

### 遗留

- 未复现真实越权与耗时，修复前需补对应测试（权限 403/200、SQL 条数断言、执行器延迟断言）。
- 本记录只写证据与候选决策；代码改动后的验证与决策另起记录，并按 `docs/decisions/` 补 ADR。

### 执行状态（2026-12-03）

- 第 1 项"助教课程边界"已完成：R-005 / ADR-019，证据见 `docs/审查记录/助教能力按课程收口/README.md`。
- 第 2～6 项已完成，证据分别见 `docs/审查记录/生产门禁与BFF前缀白名单/`、`AgentBFF-5xx脱敏/`、`管理端性能收口/`、`治理速度收口/`、`边缘守卫/`。

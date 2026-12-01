# 踩坑：Agent 工具审计契约漂移

日期：2026-12-01
归类：运行时缺陷修复 / 跨服务契约
影响：聊天问答间歇失败；知识树等任务的计划审计会稳定失败

## 现象

- 同一模型、同一服务，一部分问答成功，一部分失败。
- 前端只显示“运行记录未完成，请稍后重试”一类通用错误。
- Agent 日志出现 `{"event":"agent_audit_failed","phase":"plan",...}`。
- 后端同 trace 返回 400，detail 形如：
  `Input should be 'searchCourses', 'searchQuestions', 'fetchTags' or 'fetchModerationTarget'`。

## 证据链

1. Agent 计划可用工具来自 `agent/src/auth/role-capabilities.ts` 的 `COMMON_READ_TOOLS`（13 个公共只读工具）。
2. 聊天计划按 `COMMON_READ_TOOLS + 管理员角色动作` 裁剪：`agent/src/loop/planned-tools.ts`。
3. 计划 schema 对 `toolName` 只要求非空字符串：`agent/src/types/plan.ts`；校验只检查是否在当前 registry：`agent/src/loop/plan-executor.ts`。
4. 计划在执行工具前先写审计：`agent/src/loop/planned-tools.ts` 的 `recordPlan`。
5. 后端审计只接受 4 个工具名：`backend/app/modules/governance/schemas.py` 的 `AuditPlanStep.tool_name`。
6. 后端 422 归一为 400：`backend/app/core/errors.py`；Agent 将审计失败包装为 `AuditPersistenceError`：`agent/src/observability/persistent-audit.ts`。

## 根因

不是模型“回答质量差”，是工程契约未对齐：

- **需求持续增长**：Agent 从基础 4 个只读工具扩展到知识树、课程上下文、教材 RAG、联网检索、角色动作等；后端审计枚举停在初始版本。
- **同一事实存在多份定义**：角色能力、任务裁剪、工具注册表、计划校验、后端审计各有一份清单，没有单一事实源。
- **缺少跨服务契约测试**：任一侧新增工具都不会让另一侧测试失败。
- **失败点被放大**：审计在工具执行前同步写入，任一未知工具名会让整次运行失败，而不是只丢审计。
- 模型只是触发者：它会从实际注册工具中选择，选到旧 4 个就成功，选到扩展工具就失败，所以表现为间歇。

`JSON Schema propertyNames` 兼容性警告会降低结构化输出稳定性，但不是本次失败的直接原因。

## 修复

- 以 Agent 的 `role-capabilities.ts` 为唯一人工维护源，导出 `PLAN_TOOL_NAMES`。
- 用脚本生成后端契约文件 `backend/app/modules/governance/plan_tools.json`；后端审计读取该文件校验 `tool_name`，不再手写 `Literal`。
- 新增契约测试：Agent 测试逐项比对后端 JSON 与本侧清单；后端测试校验清单内全部工具可接受、清单外拒绝。
- `agent_audit_failed` 日志补 `status` 与 `detail` 摘要，保留现场定位证据。

## 防复发

- 新增或重命名计划工具时，必须同时更新契约并重新生成 JSON。
- 不允许在第二个服务手写同一工具名枚举。
- CI 中 Agent 与后端测试都覆盖契约；任一侧漂移即失败。

## 决策说明

- 选 Agent 的 `role-capabilities.ts` 作为唯一人工维护源：它表达“计划可用工具”的角色上限，最接近审计需要的取值集合。
- 后端不再手写第二份枚举，改为读取生成的 `plan_tools.json`；生成物入库并纳入测试，避免部署时缺文件。
- 不采用“后端接受任意字符串”换兼容：会削弱审计白名单；仍保留清单外拒绝。
- 生成物放 `backend/app/modules/governance/`：后端 Docker 构建上下文是 `backend/`，服务内可随源码直接部署。

## 验证记录

- 后端：`uv run pytest tests/test_agent_run_events.py -q` → 15 passed；`uv run ruff check ...` → All checks passed。
- Agent：`npm test -- tests/plan-tools-contract.test.ts` → 1 passed；`npm test -- tests/persistent-audit-serial.test.ts tests/integration-run.test.ts` → 11 passed；`npm run typecheck`、`npm run lint` 通过。
- 契约生成：`npm run contract:tools` → wrote 18 plan tools。
- 未验证：真实 DeepSeek 聊天回归（需 API Key 与完整运行环境）；`knowledge_tree` 真实任务审计回归。

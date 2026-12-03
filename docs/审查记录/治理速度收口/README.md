# 治理速度收口（模块 5）

> 日期：2026-12-03
> 子块：5a 执行器连抽 → 5b 审批并行/轮询提速 → 5c 阶段埋点 + trace

## 设计依据

- 审计结论：执行器成功一单后固定等待、一轮内逐单串行等待审批、认领候选存在 N+1、审批读取带行锁、阶段耗时无统一埋点。
- 工作流状态机约束：`GovernanceLoopState` 只允许一个 `pending_ref`，`wait_approval` 必须在 `acting` 相位发出。
- 既有保障：审批结果未知只核对/重试同一 execution，不换 request 重执行；执行器三次未知即停。
- `.trae/rules/coding-style.md`：开发期只跑改动范围冒烟 + 所属服务 lint。

## 变更

### 5a 执行器连抽

- `runGovernanceJob` 返回是否认领到任务；`tick` 在成功处理一单后立即继续 `claim`，队列排空才进入 5s 轮询等待。
- 单次 tick 的 180s 总超时不变。

### 5b 审批并行 + 轮询提速

- 一轮内先顺序建单（3 单上限不变），再共享轮询节拍等待审批：每 tick 并行读取所有待审申请，任一 `invalidated` 立即结束等待；轮询间隔 5s → 1s。
- 状态机事件仍在拿到结果后按动作顺序落账（`wait_approval` → `approval_resolved`），保持单 `pending_ref` 与断点续跑语义。
- 执行阶段仍按顺序，避免同一目标并发处置。
- 后端 `read_request` 改为普通查询；仅过期关闭时重新加行锁并复核状态。
- 后端认领新增 `repository.get_claim_candidate`：先取 `request_id`，再按 approval → job 顺序加锁（与撤销/审批一致），复用 `populate_existing` 的 identity map 读取 job。

### 5c 阶段埋点 + trace

- `governance-steps` 统一输出 `{"event":"governance_step","stage","task_id","trace_id","duration_ms"}`，失败也记录；`approval_poll` 仍记 `active_ms: 0`。
- `createWorkflowClient(traceId)` 透传 `x-trace-id`；工作流把 `task.trace_id` 传入 observe/propose/approval/execute/finish。

## 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| Agent 治理测试 | `npm test -- governance-executor governance-workflow-loop governance-steps workflow-client-errors` | 21 passed（先 RED：连抽、并行、共享节拍、trace、日志缺失） |
| Agent 类型 / lint | `npx tsc --noEmit` / `npm run lint` | 通过 |
| 后端执行链路 | `uv run pytest tests/test_governance_execution*.py -q` | 27 passed / 2 skipped |
| 后端 ruff / lint-imports | `uv run ruff check ...` / `uv run lint-imports` | 通过 / 5 contracts kept |

## 决策说明

- 并行只覆盖“等待审批”，覆盖范围最小且不改变处置顺序；状态机事件串行落账，避免扩展 `pending_ref` 为多引用。共享节拍让 N 个待审动作每 tick 各读一次、只等一次，任一失效即停止等待，避免请求与日志随动作数线性放大。
- 建单改为全部先行后，若中途建单失败，本轮尚未执行任何动作（`completed_actions` 由 `["hide"]` 变为 `[]`）；这是顺序调整的预期结果，测试已同步。
- 认领按 approval → job 两段加锁，而不是单条联表 `FOR UPDATE`：MySQL 以 job 为驱动表时会反转锁序，与 `cancel_request` 的 approval → job 形成 ABBA 死锁；代价是每候选多一条 `request_id` 查询。
- 读审批去锁后，过期关闭仍走加锁 + 复核，避免并发读把刚通过的申请误关。

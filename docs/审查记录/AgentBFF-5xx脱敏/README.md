# Agent BFF 上游 5xx 脱敏

> 日期：2026-12-03
> 范围：模块 3（A 计划第 3 项）

## 设计依据

- `specs/status.md` P0-7 / R-004：BFF 上游 5xx 必须脱敏，不能把堆栈、内部地址或依赖线索透给浏览器。
- 模块 2 已为业务后端 BFF 建立 `gatewayError` 统一响应；本次按审计结论把同一函数抽到 shared，Agent BFF 复用，避免两套文案与状态码映射漂移。
- `.trae/rules/coding-style.md`：前端通用组件/工具放 `src/components/`、`src/shared/`，服务端路由只做转发。

## 变更

- 新增 `src/shared/utils/bff-gateway.ts`：`gatewayError(status: 502 | 503 | 504, traceId)`，统一 `{ code, data: null, message }`、`x-trace-id` 与 `retry-after: 5`。
- 业务后端 BFF 改为引用该函数，删除本地副本。
- Agent BFF：上游 `>= 500` 时取消响应流、记录 `bff_agent_upstream_error` 摘要，并返回统一网关错误；`503` 保留状态，其余 5xx 归为 `502`。
- 4xx JSON、204 空响应与 SSE 流式透传行为不变。

## 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| Agent BFF 测试 | `npm test -- "src/app/api/agent/[...path]/route.test.ts"` | 18 passed（先 RED 2 项失败） |
| 业务 BFF 回归 | `npm test -- "src/app/api/backend/[...path]/route.test.ts"` | 15 passed |
| 前端 lint | `npm run lint` | 通过 |
| 前端类型检查 | `npx tsc --noEmit` | 通过 |
| 前端规则自检 | `npm run check:rules` | 0 个提示 |

RED 证据：上游 500 原样返回 500；上游 503 HTML 被直接透传导致 JSON 解析失败。

## 决策说明

- 统一函数放在 `src/shared/utils/` 而非两个 route 各留一份，保证文案、状态码与重试头只有一个事实源。
- 仅处理 5xx；4xx 属于业务契约，保留后端原始 JSON 供前端展示具体校验信息。
- 上游 504 与 500 同样归为 502，避免浏览器侧把上游超时误判为本地网关超时；本地 fetch 超时仍由各路由各自处理（Agent BFF 当前以 503 提示 AI 不可用）。

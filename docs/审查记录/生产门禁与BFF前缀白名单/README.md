# 生产服务 token 门禁 + BFF 前缀白名单

> 日期：2026-12-03
> 范围：模块 2（A 计划第 2 项）

## 设计依据

- `docs/decisions/ADR-012-*.md`：生产密钥必须非默认值，弱密钥启动即失败。
- `specs/status.md` P0-1「T-23B 生产密钥门禁」：此前只覆盖 JWT 与数据库密码，服务间 token 仍可能带开发默认值上线。
- `.trae/rules/conventions.md` §4：Agent 只经 `/internal/agent/*` 白名单接口访问后端，BFF 不应成为任意代理。
- 现有实现：`backend/app/modules/governance/router_executions.py` 的 `require_executor` 已要求执行器凭证独立且不同于 `agent_service_token`；本次把同一规则提前到生产启动阶段。

## 变更

- 后端 `app/core/config.py`：
  - `agent_service_token` 默认值提为常量 `DEFAULT_AGENT_SERVICE_TOKEN`；
  - `debug=False` 时校验服务 token：非默认值且至少 32 字节；
  - 治理执行器或工作流开启时，校验 `governance_executor_token`：非空、至少 32 字节、且不得等于 `agent_service_token`。
- 前端 `src/app/api/backend/[...path]/route.ts`：
  - 仅允许首段 `api`；
  - 逐段拒绝 `.`、`..`、解码后含 `/` 或 `\` 的分段；非法路径直接 400，不发起上游请求。
- 部署件：`.env.prod.example` 补 token 强度与执行器独立凭证说明；`docker-compose.prod.yml` 透传执行器 token 与治理开关。

## 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 后端门禁测试 | `uv run pytest tests/test_config_prod_guard.py -q` | 8 passed |
| 后端 lint | `uv run ruff check app/core/config.py tests/test_config_prod_guard.py` | All checks passed |
| 分层契约 | `uv run lint-imports` | 5 contracts kept, 0 broken |
| BFF 路由测试 | `npm test -- "src/app/api/backend/[...path]/route.test.ts"` | 15 passed |
| 前端 lint | `npm run lint` | 通过 |
| 前端类型检查 | `npx tsc --noEmit` | 通过 |

RED 证据：新增测试先行执行时，后端 2 项失败（默认/弱 token 未拒绝、治理无独立执行器 token 未拒绝），BFF 2 项失败（非法路径仍请求上游）。

## 决策说明

- 长度阈值统一用 32 字节，与 JWT 门禁保持一致；未引入额外的弱值黑名单，避免把运维口令策略写死在代码里。
- 执行器 token 只在治理开关开启时强制，未开启时保持空值，避免无关部署被迫配置。
- BFF 白名单只放行 `api`，内部接口 `/internal/**` 不暴露给浏览器侧；路径校验放在构造目标 URL 之前，避免先拼出可穿越地址。
- 未扩大请求头白名单：当前仅透传 `content-type`，并自行注入 `authorization` 与 `x-trace-id`，无客户端可控的额外转发头。

# 管理端性能收口（模块 4）

> 日期：2026-12-03
> 子块：4a 索引 → 4b 用户搜索防抖 → 4c 工单列表瘦身 → 4d 总览聚合缓存 → 4e principal 短 TTL 缓存

## 设计依据

- `.trae/rules/coding-style.md`：开发期按改动范围跑冒烟 + 所属服务 lint；表结构变更必须走 Alembic。
- 越权与性能审计结论：管理端列表存在无索引筛选、逐键请求、列表携带大字段、重复请求与每请求查库等问题。
- 既有缓存口径：课程/标签/榜单使用 30s 进程内只读缓存（ADR-012），个人 principal 与助教能力使用短 TTL 进程内缓存。

## 4a 补索引

### 变更

- 迁移 `t26_admin_perf_indexes`（`down_revision = t25_course_assistant`），按存在性幂等创建：
  - `appeals.ix_appeals_status`
  - `questions.ix_questions_created_at`
  - `users.ix_users_role_status(role, status)` 与 `users.ix_users_status(status)`
  - `moderation_cases.ix_moderation_cases_source`
- 同步模型索引声明：`Question.created_at`、`User.__table_args__`、`Appeal.status`、`ModerationCase.source`。

### 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 迁移往返测试 | `uv run pytest tests/test_admin_perf_indexes_migration.py -q` | 1 passed（先 RED：revision 不存在） |
| 单头检查 | `uv run alembic heads` | `t26_admin_perf_indexes (head)` |
| 本地库升级 | `uv run alembic upgrade head` | t25 → t26 成功 |
| ruff / lint-imports | `uv run ruff check ...` / `uv run lint-imports` | 通过 / 5 contracts kept |

EXPLAIN 前后对比（临时库克隆 schema，合成数据：questions 8000、users 3000、moderation_cases 5000、appeals 3000）：

| 查询 | 前 | 后 |
| --- | --- | --- |
| 问题列表按 `created_at DESC` | `ALL`，`Using filesort` | `index`，`ix_questions_created_at`，无 filesort |
| 用户 `role + status` | `PRIMARY` 扫描 + `Using where` | `ref`，`ix_users_role_status`，`Using index` |
| 用户仅 `status` | `PRIMARY` 扫描 + `Using where` | `ref`，`ix_users_status`，`Using index` |
| 申诉 `status=pending` | `PRIMARY` Backward scan + `Using where` | `ref`，`ix_appeals_status`，`Using index` |
| 工单 `source=agent` | `PRIMARY` Backward scan + `Using where` | `ref`，`ix_moderation_cases_source`，`Using index` |

### 决策说明

- 用户索引采用 `(role, status)` 复合 + `status` 单列：复合覆盖双条件筛选，单列覆盖只按状态查封禁列表。
- 申诉与工单仅加单列索引：InnoDB 二级索引隐含主键，`ORDER BY id` 可直接走索引顺序，无需显式 `(status, id)`。
- 迁移对表/索引已存在保持幂等，便于测试预建 schema 后 stamp 升级。
- 临时对比库验证后已删除，未改动业务库数据。

## 4b 用户搜索防抖

### 变更

- `AdminUsersView` 增加 300ms 防抖值 `debouncedKeyword`：输入框实时回显，列表请求只在停止输入 300ms 后发出。
- 请求参数、依赖与空态判定统一使用防抖值，避免输入过程中重复请求或空态闪烁。

### 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 用户管理测试 | `npm test -- "src/features/admin/AdminUsersView.test.tsx"` | 12 passed（先 RED：连续输入仍发 2 次请求） |
| 前端 lint | `npm run lint` | 通过 |
| 前端类型检查 | `npx tsc --noEmit` | 通过 |

### 决策说明

- 防抖放在视图内而非新建通用 hook：当前只有用户搜索一个消费点，避免一次性抽象。
- 角色/状态筛选不走防抖：下拉是离散选择，立即请求符合预期；输入变化仍会重置到第一页。

## 4c 工单列表瘦身

### 变更

- 后端新增 `ModerationCaseListItem`：列表只返回队列字段，不含 `snapshot`、`manager_feedback`、`agent_decision`、`decision_trace`。
- `repository.list_moderation_cases` 用 `load_only` 限定查询列，避免把正文/证据从数据库读出后再丢弃。
- 新增 `GET /api/governance/moderation/cases/{case_id}` 详情接口（仅管理员），继续返回完整 `ModerationCaseOut`；不存在返回 404。
- 前端列表类型改为 `ModerationCaseListItem`；审批中心选中工单后按 id 拉详情，处置成功同时刷新列表与详情。

### 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 工单接口测试 | `uv run pytest tests/test_moderation_center.py -q` | 11 passed（先 RED：列表仍含 snapshot、详情路由 404） |
| 前端审批相关测试 | `npm test -- ApprovalCenterView ModerationCasesView AdminReviewPanel` | 15 passed |
| 后端 ruff / lint-imports | `uv run ruff check ...` / `uv run lint-imports` | 通过 / 5 contracts kept |
| 前端 lint / tsc | `npm run lint` / `npx tsc --noEmit` | 通过 |

### 决策说明

- 详情单独取一次而非在列表保留快照：队列页多选浏览时总传输量下降，且快照只在真正查看时加载。
- 处置接口响应保持完整字段，前端处置后直接用返回值提示，不额外依赖列表。
- `related_cases`（运行详情内关联工单）仍用完整 schema：属于单次详情场景，不受列表瘦身影响。

## 4d 总览聚合 + 短 TTL 缓存

### 变更

- 后端新增 `GET /api/governance/overview`（仅管理员），一次返回 `users`、`today_questions`、`pending_cases`、`agent_proposed_cases`、`pending_appeals`。
- 计数通过各模块公开 service：identity `count_users`、qa `count_questions_since`、governance 工单/申诉计数。
- `overview_cache` 进程内 TTL 缓存（`overview_cache_ttl_seconds=30`），与课程/标签/榜单口径一致；测试夹具逐用例清空。
- 前端总览由 5 个列表请求改为 1 次 `fetchAdminOverview`；失败时 5 张卡统一显示 "-"。

### 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 总览接口与缓存 | `uv run pytest tests/test_admin_overview.py -q` | 2 passed（先 RED：接口不存在） |
| 总览前端 | `npm test -- "src/features/admin/AdminOverviewView.test.tsx"` | 4 passed，断言聚合请求仅 1 次 |
| 后端 ruff / lint-imports | `uv run ruff check ...` / `uv run lint-imports` | 通过 / 5 contracts kept |
| 前端 lint / tsc | `npm run lint` / `npx tsc --noEmit` | 通过 |

### 决策说明

- 聚合接口内部仍是多条 COUNT 查询，但把 5 次浏览器往返降为 1 次；DB 侧计数走新增索引。
- 缓存 TTL 取 30s 与既有读缓存一致；多 worker 各自独立，不引入 Redis 依赖。
- 单指标失败降级能力随之取消：聚合接口失败时全部显示 "-"，避免用旧数据拼出误导性部分结果。
- “今日”按后端本地零点计算，避免前端时区换算把边界日期算错。

## 4e principal 短 TTL 缓存

### 变更

- 新增 `app/core/principal_cache.py`：`TTLCache`（默认 10s，`BACKEND_PRINCIPAL_CACHE_TTL_SECONDS` 可调）+ `invalidate_principal(user_id)`。
- `get_current_user` 先解析 token，再按用户 id 取缓存；`_load_principal` 负责查库与 401/403 校验，异常不入缓存。
- 直接封禁/解禁在提交后显式失效；治理封禁走调用方事务（repository 只 flush），依赖 10s TTL 兜底。
- 申诉用 `get_current_user_allow_banned` 仍每次查库，避免封禁用户被缓存误判。
- `TTLCache` 增加单键 `delete`，测试夹具逐用例清空 principal 缓存。

### 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| principal 缓存测试 | `uv run pytest tests/test_principal_cache.py tests/test_cache.py -q` | 7 passed（先 RED：`invalidate_principal` 不存在） |
| 身份/治理回归 | `uv run pytest tests/test_identity.py tests/test_moderation_center.py tests/test_governance_internal.py tests/test_governance_approvals_v2.py -q` | 116 passed |
| 后端 ruff / lint-imports | `uv run ruff check ...` / `uv run lint-imports` | 通过 / 5 contracts kept |

### 决策说明

- 缓存放在 framework-free 的 `core/principal_cache.py`：`identity.service` 需要调用失效，若直接依赖 `core.permissions` 会把 FastAPI 传递到 service 层并破坏分层契约（首次实现已触发 lint-imports 报错，随即拆分）。
- 缓存只存有效 principal；封禁用户每次都会重新查库并 403，不会把封禁态缓存成可放行。
- 角色变更没有独立写入入口，当前靠 TTL 生效；直接封禁/解禁属于高频治理动作，额外做显式失效。

## 模块 4 收口

| 子块 | 提交 |
| --- | --- |
| 4a 索引 | `perf: 补管理端筛选与排序索引` |
| 4b 防抖 | `perf: 用户搜索改为 300ms 防抖` |
| 4c 工单瘦身 | `perf: 工单列表瘦身并新增详情接口` |
| 4d 总览聚合 | `perf: 管理端总览合并为聚合接口并加短 TTL 缓存` |
| 4e principal 缓存 | `perf: 登录主体加短 TTL 缓存` |





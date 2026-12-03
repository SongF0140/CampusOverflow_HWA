# 任务清单（Tasks）

## 2026-11-25 运行中人工控制与工作流 skill 沉淀（T-21/T-22，R-002 已确认）

依据：spec RC-R01～R05 / SK-R01～R05、plan AX-R11、ADR-011、requirements/R-002。控制面只覆盖治理任务与管理员聊天；两个功能默认关闭；未完成不得勾选。

### T-21 运行中暂停与追加引导

- [x] T-21A 控制状态表与迁移：新增 `agent_run_controls`（运行状态、revision、pause_deadline）与 `agent_run_commands`（action、guidance、status、requested_by、trace），迁移 `rc01_run_control`；repository 只暴露普通字典。验收：`uv run alembic upgrade head` 可执行，revision 单调递增，重复 ack 幂等。专项 5 项、迁移、ruff、lint-imports 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-21A-控制状态表与迁移.md`。
- [x] T-21B 管理与内部接口：`POST /api/governance/agent-runs/{id}/control`、`POST /api/governance/agent-runs/{id}/guidance`、内部 `GET .../control?since_revision=` 与 `POST .../control/ack`；revision 冲突 409、非管理员 403、非治理/管理员聊天 400、全量审计。验收：pytest 覆盖四类错误与成功路径。专项 12 项、相邻回归 80 项、ruff、lint-imports 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-21B-控制接口.md`。
- [x] T-21C Agent 执行接线：`plan-executor` 在 step/模型调用前检查控制状态，paused 时 2s 轮询，resume 从断点继续、cancel 进入终态；管理员聊天在每次模型 turn 前同样检查；引导作为独立段落注入下一次 prompt，写 `control_*` 事件且正文不入库。验收：vitest 假后端覆盖暂停/恢复/取消/引导注入顺序。控制专项 8 项、相邻回归 150 项、typecheck、eslint 通过；后端事件契约扩展后专项 30 项 + governance 52 项、ruff 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-21C-Agent执行接线.md`。
- [x] T-21D 超时与跨实例收敛：暂停超过 30 分钟由后端惰性判定 + 定时清理自动取消并释放占位，Agent 本地兜底；两实例共享同一状态，命令只被消费一次。验收：假时钟测试 + 双实例并发 ack 测试。后端四文件 84 项、ruff、lint-imports 5 contracts、迁移 `rc02_system_commands`；Agent 控制专项 7 项、相邻回归 48 项、typecheck/eslint 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-21D-超时收敛与跨实例.md`。
- [x] T-21E 管理端最小页面：运行详情内暂停/继续/取消、引导词输入与状态回显；加载/空/错误状态齐全，交互有审计提示。验收：组件测试 + 手动走查。组件专项 8 项、相邻回归 11 项、tsc、eslint、check:rules 通过；手动走查待人工审查；见 `docs/审查记录/运行控制与skill/T-21E-管理端控制页.md`。
- [x] T-21F 验收收口：关闭 `RUN_CONTROL_ENABLED` 时行为与现状一致；开启后回归预算（8 步/12 次/60 秒/180 秒）、审批与取消语义不变；status 与审查记录同步。Agent 关闭态 8 文件 158 项、开启态核心 5 文件 118 项、后端控制 71 项、typecheck/eslint 通过；真实环境手动走查待人工审查；见 `docs/审查记录/运行控制与skill/T-21F-开关关闭与回归收口.md`。
- [x] 评审修复（T-21C/D、T-22A 范围）：暂停期间控制轮询失败/超时保持暂停，不再把空快照当成恢复；`cancelled` 为终态，后续 resume/pause/guidance 返回 409；控制命令透传真实 `X-Trace-Id`，不再伪造 `admin-{id}`；skill 两表纳入迁移基线排除集，并修复 Alembic 同进程迁移禁用应用 logger。后端全量 912 passed / 29 skipped，Agent 控制专项 26 项、typecheck/eslint、ruff、lint-imports 通过；见 `docs/审查记录/运行控制与skill/T-21-评审问题修复.md`。

### T-22 长期工作流 skill 沉淀

- [x] T-22A skill 表与迁移：新增 `workflow_skills` 与 `workflow_skill_versions`（含 content JSON、source_run_id、status、current_version），迁移 `sk01_workflow_skills`；`sk02_skill_proposal_source_unique` 为提案来源运行增加唯一约束。验收：迁移可执行，版本唯一，归档不破坏历史引用。专项 4 项、迁移 `sk01_workflow_skills`、ruff、lint-imports 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-22A-skill表与迁移.md`。
- [x] T-22B 管理接口：列表/详情、创建草稿、编辑、发布（新版本并置 current_version）、启停、归档删除、历史版本；仅 active 管理员，全部审计。验收：pytest 覆盖权限、版本递增、归档与发布回滚。专项 8 项、相邻治理回归 69 项、ruff、lint-imports 5 contracts 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-22B-管理接口.md`。
- [x] T-22C 内部读取与 Agent 注入：`GET /internal/agent/skills` 与版本详情；Agent 按任务类型/课程匹配，≤3 条、≤4000 字符、额外 token ≤1500，仅展开第 1 条详情，30s TTL，失败降级为空。验收：vitest 覆盖匹配优先级、截断、缓存过期与后端失败。后端专项 3 项 + 相邻 8 项、ruff、lint-imports 5 contracts；Agent 专项 8 项、规划回归 37 项、typecheck、eslint 通过；待人工审查；见 `docs/审查记录/运行控制与skill/T-22C-内部读取与Agent注入.md`。
- [x] T-22D 提案生成：成功运行结束后仅从最终计划的步骤 ID、白名单工具序列和固定检查项生成结构草案，不保留模型 objective、工具参数或用户原文；附 `source_run_id`，敏感文本由 Agent 与后端双重过滤。`sk02_skill_proposal_source_unique` 提供数据库唯一约束，并发插入冲突时回滚并回读已有提案。服务级 `/internal/agent/skills/proposals` 只创建 draft，不提供发布能力；草稿发布前不进入注入列表。Agent 专项 5 项、客户端契约 1 项、后端专项 4 项、迁移 1 项通过；真实 MySQL 并发用例已补，未配置专用库时明确跳过；待人工评审。
- [x] T-22E 管理端最小页面：新增 `/admin/agent/skills`，支持状态/任务/课程筛选、分页、创建/编辑草稿、发布、回滚、启停、归档与版本回看。后端无“驳回”接口，页面不伪造该动作，保留草稿即不发布。WorkflowSkillsView 8 项覆盖筛选、创建、草稿优先加载、详情失败、发布刷新、启停、归档与末页回退；待人工评审。
- [ ] T-22F 量化验收：已新增 `bench:skill-reuse` 门槛判定器与恰好 20 条样本校验，计算重复检索、输入 token、成功率和 P95；支持 `--dataset` 与 `--require-real`。当前仅有明确标注的 synthetic pipeline fixture，验证器 6 项通过，真实人工标注治理样本与模型 A/B 尚未提供，故不勾完成并保持 `SKILL_INJECTION_ENABLED=false`。


## 2026-11-27 运行时缺陷修复（T-23，R-003 已确认）

依据：requirements/R-003、ADR-012。按 P0 → P1 顺序实施；未验证不得勾选。

- [x] T-23B 生产密钥门禁（P0）：Compose 对 `MYSQL_ROOT_PASSWORD`、`BACKEND_JWT_SECRET` 使用必填语法；`Settings` 在 `debug=False` 时校验 JWT 非默认且 ≥32 字节、数据库密码非空/非 root 且 ≥12 字符，失败即启动失败；新增 `deploy/.env.prod.example`。验收：弱密钥/缺密钥启动失败，合法配置通过；pytest 覆盖四类配置。配置单测 4 项、ruff 通过；Compose 缺变量退出码 1、强配置退出码 0；待人工审查；见 `docs/审查记录/运行时缺陷修复/T-23B-生产密钥门禁.md`。
- [x] T-23A 多 worker 与连接池（P1）：入口运行时探测 CPU/内存，按 `min(CPU, 内存GB, DB_CONNECTION_BUDGET//20)` 计算 worker（`WEB_CONCURRENCY` 可覆盖），每 worker 池 10+10、`pool_timeout=5s`；连接池等待超时映射 503。验收：100 并发 60s 成功率 99.81%、P95 378.9ms、0 条 `QueuePool limit`；38 次池饱和均快速返回 503。worker 计算单测 4 项、池单测 3 项、ruff、lint-imports 通过；见 `docs/审查记录/运行时缺陷修复/T-23A-连接池与多worker.md`。
- [x] T-23C BFF 网关错误（P1）：上游超时普通接口 60s / 导出 300s；连接失败 502、超时 504，统一响应带 trace id 与 `retry-after`，消息脱敏。验收：BFF 专项 8 项、tsc、eslint 通过；断连实测 502，挂起单测 504，现有登录/401/CSV 用例无回归；见 `docs/审查记录/运行时缺陷修复/T-23C-BFF网关错误映射.md`。
- [x] T-23E 高并发容量评估：1000/10000 并发压测定位同步栈边界。1000 并发成功率 14.28%（2647 次 503、408 次超时）；10000 并发全部失败（16119 次连接拒绝、2758 次超时）。结论：当前 5 worker × 20 连接不支持 1000+ 并发，需异步化、入口排队与水平扩容；已记入 `docs/审查记录/运行时缺陷修复/T-23E-高并发容量评估.md`。
- [x] T-23F 入口保护与热点读缓存：Nginx `/api/` 每 IP 1000 连接、1000r/s burst 2000，`/internal` 拒绝，429/503 JSON；后端课程/标签/榜单 30s 进程内 TTL 缓存，anyio 线程 200/worker，uvicorn backlog 4096；压测脚本改为 keep-alive 并预热。验收：新增与相关测试 16+183 项、ruff、lint-imports、compose config 通过；100 并发 100%、P95 271.7ms；1000 并发 83.01%、P95 6.29s，仍差 99%/1s，下一步需减少数据库往返或异步化；见 `docs/审查记录/运行时缺陷修复/T-23F-入口保护与读缓存.md`。
- [ ] T-23D 验收收口：三项冒烟与后端全量通过，CI 绿；`status.md` 与审查记录同步。当前缓存/线程池改动尚未跑后端全量。

## 2026-11-28 验收反馈整改（R-004）

依据：`z_测试反馈/acceptance-review/`、`specs/requirements/R-004-acceptance-remediation.md`、spec E-04/US-16。

- [x] T-24A Phase 0 复验：认证落库与投票 toggle 用 81 项 pytest 证明正确；BUG-CERT/BUG-VOTE 重分类为测试口径误判，不改业务代码。见 `docs/审查记录/验收整改/R-004-Phase0.md`。
- [x] T-24B 申诉入口对齐：新增 `GET /api/appeals/eligibility`，页面按“有可申诉工单”展示表单，不再只认 banned。验收：后端 9 项、前端 10 项、tsc/eslint 通过。
- [x] T-24C 入口边界配置：`backend` 端口绑定改为 `127.0.0.1:${BACKEND_PORT}:8000`，公网只留 Nginx；`docker compose config` 退出码 0。运行时限流仍待目标环境验证。
- [ ] T-24D 验收断言重跑：`campus-overflow-ai/tests/acceptance/` 脚本已随主干补回；仍缺目标环境测试账号与稳定服务，160 条全量重跑尚未完成。
- [ ] T-24E 混合旅程 100 VU：登录后浏览/搜索/详情/投票/通知混合，稳态 ≥30 分钟，P95 ≤800ms、P99 ≤2s、错误率 <1%。
- [x] T-24F 部署错误说明：补齐目标服务器升级、应用回滚、数据库恢复、失败矩阵和发布记录模板；在构建新镜像前保存旧 `latest` 为上一版本标签，统一从 `campus-overflow-ai/` 执行并回滚旧 Compose/Nginx；明确不可逆迁移不默认 downgrade，优先恢复升级前备份。本机未执行部署，真实演练仍归目标环境验收。见 `docs/审查记录/验收整改/T-24F-部署升级回滚恢复清单.md`。
- [x] T-24G BFF 上游 5xx 脱敏：5xx 不再透传正文，503 保留、其余 502，2xx 非 JSON 返回 502；新增 3 项测试，路由共 11 项、tsc/eslint 通过。见 `docs/审查记录/验收整改/R-004-第二轮反馈.md`。
- [x] T-24H 多 worker 验收启动器：新增 `backend/scripts/serve.py`，按 CPU/连接预算启动 uvicorn；解决本机默认单 worker 导致混合压测失真。
- [x] T-24I 认证/投票 MySQL 持久化复验：独立库 `campus_overflow_test`，认证 3 项（认证/重复/撤销，新连接查库）、投票 10 项（首次/重复/改票/并发及分数），共 13 passed、ruff 通过；确认 toggle 契约。验收侧仍需按其环境再跑一次。见 `docs/审查记录/验收整改/R-004-MySQL持久化复验.md`。
- [x] T-24J 申诉页恢复能力：资格预检失败提供“重新加载/返回首页”，提交入口增加 `isSubmitting` 二次防重；组件 11 项、tsc/eslint 通过。浏览器全局走查仍待做。

## 2026-12-03 越权与性能审计整改（R-005 起）

依据：`docs/审查记录/越权与性能审计/README.md`、`specs/requirements/R-005-course-scoped-assistant.md`、ADR-019。按安全 → 性能顺序实施；未验证不得勾选。

- [x] T-25A 课程级助教关系（P0）：新增 `course_assistants` 迁移与 courses 模块申请/收件箱/审核/本人列表接口；删除 users 四个全局认证字段；教师限本人课程，管理员全部。验收：`test_course_assistant.py` 10 项覆盖申请/重复/驳回重申/越权审核/收件箱范围；迁移 SQLite 与 MySQL 升级通过；ruff、lint-imports 通过。见 `docs/审查记录/助教能力按课程收口/README.md`。
- [x] T-25B 能力校验与身份契约（P0）：`certify_answer`/`recommend_answer` 按课程 approved 关系校验；删除 `require_graduate_assistant` 与 `UserPrincipal.assistant_cert_status`；内部 principal 改返回 `assistant_course_ids`。验收：跨课程 403/本课程 200、Agent principal 契约测试；Agent 全量 855 项通过。
- [x] T-25C 前端按课程入口（P0）：助教认证卡片按课程申请；审核板显示课程；问题详情推荐按钮按课程；教师工作台/课程列表/返回链接仅在至少一门 approved 课程时出现。验收：合并远端后前端全量 98 文件 / 637 项通过，tsc/eslint 通过。

## 2026-11-24 计划内无依赖步骤并行（SA-07，R-001 已确认）

依据：spec SA-R07、plan AX-R10、ADR-010、requirements/R-001。默认关闭，开启后仅并发行内无依赖的只读步骤；一个 job 仍占一个槽。未完成不得勾选。

- [x] SA-07A 执行器依赖分层与并发：`agent/src/loop/plan-executor.ts` 增加 `$sN` 依赖分析、同层并发、单计划在途上限 4；含 `propose*` 的计划回退串行；8 步 / 12 次 / 60 秒 / 180 秒不变。专项 9 项、typecheck、eslint 通过；待人工审查；见 `agent/tests/plan-parallel.test.ts`。
- [x] SA-07B 实例信号量、预算与审计串行：进程级在途上限 12（`MAX_INFLIGHT_TOOL_CALLS`）；并发下预算不超发；401/403、策略错误、取消终止全部在途；`PersistentRunAudit` 事件写入串行、`sequence_no` 严格递增。审计串行专项 1 项、相邻回归 103 项、typecheck、eslint 通过；待人工审查；见 `agent/tests/persistent-audit-serial.test.ts`。
- [x] SA-07C 全局开关：后端新增 `system_settings` 表与迁移 `sa07c_system_settings`，管理员 `GET/PUT /api/governance/settings/plan-parallel` 与内部只读 `GET /internal/agent/runtime-config`；Agent `runtime-config.ts` 30s TTL、失败沿用缓存/默认关闭并接线 `runPlannedTools`；管理员设置页已于 2026-11-26 接入。专项 5 项、Agent 配置 6 项、typecheck/eslint/ruff/lint-imports 通过；见 docs/审查记录/计划内并行/SA-07C-07E.md。
- [x] SA-07D 验收：专项 11 项覆盖依赖不并发、单计划上限、实例上限、预算、失败传播、治理建单不重不漏；`npm run bench:plan-parallel` 同计划 8 步串行 p95 1025.1ms → 并行 259.7ms，下降 74.7%（门槛 30%）；见 docs/审查记录/计划内并行/SA-07C-07E.md。
- [x] SA-07E 收口：agent 相关 53 项、backend 设置 5 项与 governance internal 54 项回归、agent typecheck/eslint、backend ruff/lint-imports 全部通过；status 已同步，审查记录已落；见 docs/审查记录/计划内并行/SA-07C-07E.md。

## 2026-11-19 子 Agent 池与治理可见性（SA-01～SA-06，设计已确认）

依据：spec 2026-11-19 SA-R01～R06 / US-24，plan AX-R09。每实例 8 槽（3 治理 + 5 问答），同进程逻辑隔离、外部执行走沙箱，主 Agent 统一编排与记忆整理；qa 槽空闲可支援治理。以下任务逐项实施，未完成不得勾选。

- [x] SA-01 编排器与槽位调度：新增 `agent/src/orchestrator/slot-pool.ts` 与 `scheduler.ts`，实现固定 3+5 槽、qa 优先、空闲 qa 支援治理、qa 回压时安全检查点归还、超限排队或明确繁忙；导出池状态快照供观测。本地实现，待人工审查；专项 11 项、typecheck、eslint 通过，生产入口已由 SA-02B 接线；见 docs/审查记录/子Agent池与治理可见性/SA-01槽位调度.md。
- [x] SA-02 子 Agent 上下文隔离：新增 `agent/src/orchestrator/run-context.ts` 与 `agent/src/agents/runner.ts`，每个任务独立 principal/客户端/工具表/预算/trace，复用槽位时整体重建；复用现有 `agents/controller.ts` 收窄工具；子 Agent 不写共享记忆，外部执行统一经沙箱。让位重排按同一 `job_id` 从检查点续接，不重放已提交动作，预算与治理轮次不因让位重置。本地实现，待人工审查；专项 6 项、联合 17 项、回归 34 项、typecheck、eslint 通过；生产入口已由 SA-02B 接线；见 docs/审查记录/子Agent池与治理可见性/SA-02运行隔离与续接.md。
  - [x] SA-02B 生产入口接线（2026-11-19 用户指定先行）：新增 `agent/src/runtime/agent-pool.ts`，`chat` 走问答槽，`moderation_scan` 走治理槽，其余任务走问答槽；池饱和任务返回 503、聊天返回 SSE 繁忙事件；`maxWaiting=0` 仅禁止排队不禁止立即执行。专项 4 项、联合 21 项、路由回归 33 项、typecheck、eslint 通过；待人工审查；见 docs/审查记录/子Agent池与治理可见性/SA-02B生产入口接线.md。
- [x] SA-03 后端可观测扩展：`agent_runs` 增加 `parent_run_id`、`actor_kind`、`slot_kind`、`slot_id` 与 Alembic 迁移；内部运行/工具写入接受并回显这些字段；保持旧记录 null 兼容。迁移 `sa03_agent_run_pool` 已在本地 MySQL 执行到 head；专项与回归 26 项、ruff、lint-imports 通过；Agent 侧上报归属字段待 SA-04 接线；见 docs/审查记录/子Agent池与治理可见性/SA-03运行归属字段.md。
- [x] SA-04 池状态接口与管理端页面：内部只读 `GET /internal/agent/agent-pool/status`，Agent 管理路由 `/agent/admin/pool`，`/admin/agent-runs` 增加“运行池”区块（槽位、队列、等待、子 Agent 运行与工具调用）。已本地实现待审查：Agent 池接口 2 项、回归 45 项、typecheck/lint；前端视图 3 项、tsc/lint/check:rules 通过；Agent 已上报 actor/slot 归属字段；见 docs/审查记录/子Agent池与治理可见性/SA-04池状态与管理端.md。
- [x] SA-05 让位与终止：`POST /agent/admin/pool/{slot_id}/drain|terminate`，仅 active 管理员，写审计摘要；终止不回滚后端已执行动作，后续模型/工具调用不再执行。已本地实现待审查：让位/终止专项 3 项、调度回归 16 项、路由回归 52 项、typecheck/lint；前端视图 4 项、tsc/lint/check:rules 通过；审计摘要当前为结构化日志，未持久化后端库；见 docs/审查记录/子Agent池与治理可见性/SA-05让位与终止.md。
- [x] SA-06 并发、公平性与收口：并发测试证明 8 槽不超限、问答不被治理饿死、槽位复用不串凭证/上下文；补 Agent/后端/前端专项与 lint；真实模型与多实例容量另记验证范围，未验证不勾完成。本地收口：Agent 全量 90 文件 722 项、前端 82 文件 509 项、后端 795 passed/29 skipped，三服务 lint/类型/分层通过；新增并发专项 3 项并修复 sa03 迁移对部分基线的兼容；真实模型、多实例与生产部署仍未验证，不计入生产验收；见 docs/审查记录/子Agent池与治理可见性/SA-06并发公平性与收口.md。

## 2026-11-18 下一期四阶段（P1～P4）

- [x] P0-S1 夜间快照双槽：知识目录新增 stage/promote/rollback 与槽信息，严格校验（解析错误为 0）后才切换，版本未变不切换，旧槽保留 24 小时；定时器在 01:00 先构建快照再做离线整理，快照失败不阻塞整理。Agent 全量 67 文件 584 项、typecheck、eslint 通过。见 docs/superpowers/specs/2026-11-18-夜间快照双槽设计.md。
- [x] P0-S2 维护读模式：后端新增维护窗口中间件，默认关闭；窗口内仅放行 GET/HEAD/OPTIONS 与 `/internal/agent/`、`/api/auth/`、`/health`，其余写请求返回 503「系统维护中，当前仅支持浏览与问答」；跨午夜与非法配置按关闭处理。维护专项 20 项、合并回归 76 项通过。
- [x] P0-S3 问答索引快照：后端只读导出（可见问题、id 游标、无正文与作者）；Agent 侧游标拉取、5000 条上限、版本哈希、不可变 pack、双槽与夜间构建（`NIGHTLY_QA_SNAPSHOT_ENABLED` 默认关闭）。**读取安全与接入**：新增双凭证候选复核接口 `POST /internal/agent/user/qa-index/candidates`（服务 token + 用户 Bearer，1～50 个 id，可选课程限定，只返回未软删/未隐藏问题）；Agent 侧 `fetchQaCandidates` 做请求校验与响应一致性校验；`searchQuestions` 已在 `QA_SNAPSHOT_READ_ENABLED=true` 时用快照出候选 id 再复核，带标签、无快照、无命中或复核失败均回退后端检索。后端全量 762 passed / 26 skipped，Agent 全量 70 文件 602 passed，ruff / lint-imports / typecheck / eslint 通过。
- [x] P0-S4 回退与清理：管理员回退接口、到期清理、切换指标。新增 `SNAPSHOT_ADMIN_ENABLED`（默认 false）与 `/agent/admin/snapshots`、`/agent/admin/snapshots/rollback`（仅 active 管理员）；知识/问答双槽在访问时清理过期 previous 并记录 `*_previous_expired` 日志；夜间构建与管理员回退写入进程内最近指标（时间、动作、版本、条数、错误数、成功/失败原因，仅脱敏摘要）。Agent 专项 30 项、全量 71 文件 613 项、typecheck、eslint 通过。见 docs/审查记录/下一期四阶段/审查记录.md。
- [x] P1 夜间定时调度：新增 `nightly-scheduler.ts`，默认关闭（`NIGHTLY_CONSOLIDATION_ENABLED=false`），默认本地 01:00、回溯 14 天；进程内单定时器与运行互斥，失败只记录并安排次日，停止函数可取消。Agent 全量 67 文件 584 项、typecheck、eslint 通过；未开真实定时验收。见 docs/审查记录/下一期四阶段/审查记录.md。
- [x] P2 管理员全量扫描：新增 `patrol_scan_jobs` 表与 5 个内部接口（创建/查询/取消/进度回写/分页），游标按 `(target_type, target_id)` 分批，同刻仅一个活动任务（`active_slot` 可空唯一索引原子互斥，迁移 `p2_scan_active_slot`）；Agent 新增 `PATROL_FULL_SCAN_ENABLED`（默认 false）与管理员创建/查询/续跑/取消路由、后台执行器，逐条复核取消、单条失败隔离、单次上限 5000 条；只建 pending 工单，不处置。后端专项 15 项、全量 778 passed / 26 skipped；Agent 专项 18 项、全量 73 文件 624 项；ruff / lint-imports / typecheck / eslint 通过；迁移 `p2_patrol_scan_jobs` 与 `p2_scan_active_slot` 已升级。见 docs/审查记录/下一期四阶段/审查记录.md。
- [x] P3 教师周报增强：现状已具备周报生成、站内列表/详情与负责教师权限；补齐交付缺口——后端新增 `GET /api/courses/{id}/weekly-reports/{report_id}/export`（CSV、BOM、防公式注入，字段含课程/周次/知识点/未覆盖主题/高频标签/公开题链接，不含学生身份）；BFF 按字节透传并转发 `content-disposition`；教师知识树页新增“导出 CSV”。后端专项 5 项、前端全量 82 文件 508 项、tsc、eslint、check:rules 通过。见 docs/审查记录/下一期四阶段/审查记录.md。
- [x] P4 MCP 外部接入：`MCP_EXTERNAL_CLIENTS` 兼容旧单 token 并新增 `tokens` 主/备双凭证（1～2 个，支持 `expires_at`、独立 `external_key`）；鉴权跳过过期凭证，过期与不存在统一 401；每客户端令牌桶限流（`MCP_RATE_LIMIT_PER_MINUTE` 默认 60，超限 429 且写 `mcp_request_rejected` 审计，不创建会话）；新增 `scripts/mcp-smoke.mjs` 与 `npm run smoke:mcp`（ListTools、三个只读工具、未注册工具拒绝，`--in-process` 另验过期 401）。MCP 专项 47 项、Agent 全量 74 文件 646 项、typecheck、eslint、冒烟脚本通过；工具面仍只读，未新增写工具，未做真实外部客户端联调。见 docs/审查记录/下一期四阶段/审查记录.md。

## 2026-11-19 沙箱与 Wiki（SB-01～04）

- [x] SB-01 治理 dry-run：新增 `POST /internal/agent/user/governance-dry-run`，复用目标状态与版本校验，返回问题/回答/评论影响计数与提示；不建单、不写审计、不改状态；版本过期 409，动作/目标不匹配 400。专项 5 项通过。
- [x] SB-02 测试沙箱：新增 `deploy/test-sandbox/docker-compose.yml`（MySQL 8.4 + Postgres 18，端口 3307/5433）与 `tests/test_patrol_scan_concurrency_mysql.py`；设置 `TEST_MYSQL_URL` 时跑真实双连接并发，未设置自动跳过。本机 Docker 引擎未启动，真实用例未执行。
- [x] SB-03 MCP 沙箱：新增 `agent/Dockerfile.sandbox` 与 `deploy/mcp-sandbox/docker-compose.yml`，非 root、只读根文件系统、`cap_drop: ALL`、无数据库变量、仅本机 8790；两份 compose 均通过 `docker compose config --quiet`，镜像未构建。
- [x] SB-04 Wiki 与燃尽：新增 `wiki/Home.md`、`_Sidebar.md`、`_Footer.md`、`沙箱与验证.md`，更新治理/测试页面；燃尽脚本已生成最新 SVG 与数据表。Wiki 远端推送待执行。

## 2026-11-18 RAG 实施（RAG-01～05，用户明确要求）

依据：`docs/RAG树设计与迭代记录.md` D-029（RAG 进入实施）、D-030（改用 HNSW）。

- [x] RAG-01 embedding provider：新增 `agent/src/knowledge/rag/embedding.ts`，支持 Qwen/GLM 的 OpenAI 兼容 `/embeddings` 接口、批量 32、30 秒超时、条数/维度一致性校验；`RAG_ENABLED` 默认 false，错误信息不含 API Key；离线 `createHashEmbeddingProvider` 仅供 fixture 与测试。专项 8 项通过。
- [x] RAG-02 HNSW 索引：新增 `agent/src/knowledge/rag/hnsw.ts`，纯 TS 内存索引，余弦相似度 + L2 归一化，默认 `M=16`、`efConstruction=200`、`efSearch=64`，参数可配；300 条随机向量 Recall@10 测试不低于 0.9。专项 4 项通过。
- [x] RAG-03 关键词分支：新增 `tokenize.ts` 与 `bm25.ts`，中文双字 n-gram + 拉丁/数字标识符，BM25 `k1=1.2`、`b=0.75`，错误码/版本号等精确标识额外加权；分词与 BM25 专项 8 项通过。
- [x] RAG-04 RRF 融合：新增 `index.ts`，RRF `k=60`、`topN=20`、`topK=5` 默认，课程过滤、去重、两路 rank 回传；课程过滤时自动放大 `efSearch`，避免候选数超过默认值。专项 5 项通过。
- [x] RAG-05 评测 harness：新增 `eval.ts`、`scripts/rag-eval.mjs`、`eval/rag-fixture.json` 与 `npm run rag:eval`；输出 Recall@K/N、全证据召回、零召回、MRR、无答案命中与 P95。fixture 15 题（13 有答案 + 2 无答案）跑通，Recall@5=1.0、P95≈1.12ms；**该 fixture 使用哈希向量且无答案命中率为 1.0，只验证管线，不代表真实效果**。专项 4 项通过。真实 50 题 pilot 待教材与人工标注。
- [x] RAG-06 Agent 只读工具：新增 `rag/runtime.ts` 与 `tools/search-knowledge.ts`；`RAG_ENABLED=true` 且请求有 `courseId` 时注册 `searchKnowledge`，课程在闭包绑定，入参 `.strict()` 禁止换课程；执行前用用户凭证调用 `fetchTrustedTags` 复核课程资料权限；返回 `chunk_id/card_id/kind/title/text/score`，正文截断 800 字；运行时按“目录版本 + embedding model/baseUrl”缓存，构建/配置失败只记录脱敏摘要并降级为空结果。专项 11 项通过。
- [x] RAG 汇总验证：RAG 专项 9 文件 44 项通过，另有请求装配集成用例 1 项；Agent 全量 83 文件 691 项通过；`npm run typecheck`、`npm run lint` 通过；默认关闭、未跑真实 embedding、未做 50 题 pilot。见 `docs/审查记录/RAG实现/审查记录.md`。

## 2026-11-17 夜间离线整理（N-1/N-2）

- [x] N-1 判定反馈闭环与巡检笔记存储：新增 patrol_notes 表与迁移；内部接口读取 14 天工单判定/最终处置（不含快照与隐私原文）并按 note_key 幂等写入笔记；Agent 生成误报/漏报/规则失效三类建议，单批最多 5 条；管理员手动触发且默认关闭。后端专项 4 项、治理回归 56 项、ruff/5 契约/迁移通过，Agent 12 项与 eslint 通过。未接定时、未用真实数据验收。见 docs/审查记录/夜间离线整理/审查记录.md。
- [x] N-2 过期降级：整理流程先调用过期接口，把超过 valid_until 的 active 笔记置为 expired，重复调用幂等；过期失败不进入后续步骤并写失败终态。见同一审查记录。
- [x] N-3 规则提升、撤回与注入：笔记新增 evidence_count（迁移 n02），同类重复证据 ≥2 才进入注入候选；注入接口排除 gap/focus、过期与低置信度；新增按 id 撤回接口，撤回后立即从候选移除；管理员预览路由与巡检提示词注入均默认关闭，注入内容标注"仅供参考、不得降低风险判断"。
- [x] N-4 目标发现与缺口检测：整理任务新增 gap（建单后 ≥7 天未处置）与 focus（近窗高发但未判为规则失效）两类笔记，不参与注入；单批预算内各保留一席。后端专项 6 项、治理回归 56 项、ruff/5 契约/迁移通过；Agent 全量 573 项、typecheck 与 eslint 通过。未接定时、未用真实数据验收；申诉类缺口与课程维度因现有数据字段不足未实现。

## 2026-11-03 巡检与回调审计修复

- [x] P-01 精确不可巡检原因码、未知409不前移、真实HTTP路由回归及兼容验证；相关后端38项、Agent17项、lint/typecheck及分层通过，见docs/审查记录/巡检与回调修复/分类与路由.md。
- [x] P-02 统一监听端口解析、非默认/直接启动组合回归、CI冒烟及文档；Agent551项、后端731 passed/26 skipped、类型/lint/分层、正式build与ports/Workflow冒烟通过，见docs/审查记录/巡检与回调修复/端口与验收.md。本批本地提交，未推送部署。

## 2026-11-03 回答前网络检索与依赖升级

- [x] W-01 Agent Node24、Workflow5.3/serde5/World5.1/AI SDK7配套升级、agent-browser0.41.1及公开网页依赖；Linux535项、类型/lint及此前升级后正式构建/Workflow/dev验证通过，完整浏览器产物验收归W-03。
- [x] W-02 公共AgentTool搜索/网页工具、统一请求工厂与三角色继承、固定DNS/有界正文、来源核验及非执行DOM/Markdown浏览器适配完成；535项全量和真实CLI/独立产物验证通过，见docs/审查记录/网络检索与依赖升级/工具.md。
- [x] W-03 公共工具回答前接线、角色/来源反例、Node24/Linux535项及正式构建/三种冒烟通过，独立产物真实浏览器和新版Postgres World通过；文档收口并准备本批推送，见docs/审查记录/网络检索与依赖升级/验收.md。真实搜索密钥/效果、旧Run跨版本回放及生产验收另列。

## 2026-11-03 README整理

- [x] DOC-README 更新根/代码目录/Agent三份README，明确当前架构、存储职责、管理端治理权限、用户反馈CI成功及验收限制；按用户进一步澄清修订CHAT-01，允许学生Agent回答前使用角色/数据权限内的白名单只读与网络检索工具，网络检索接线及范围验收仍待完成。相对链接、代码块和diff检查通过，见docs/审查记录/README现状整理/审查记录.md。

## 2026-11-03 Agent Linux CI Rollup修复

- [x] CI-ROLLUP Linux Node22定位Postgres World未关联Schema导入，统一打包并保留运行资源追踪；正式build、491项测试、lint/typecheck、Workflow/dev及目录外产物真实Postgres World冒烟通过，见docs/审查记录/AgentLinuxCIRollup修复/审查记录.md；远端CI结果未确认。

## 2026-11-02 Agent CI堆内存修复

- [x] CI-HEAP 2026-11-03本地完成：2GB堆稳定复现OOM；Agent CI job显式4GB，正式构建、Workflow及开发冒烟全部通过，YAML解析通过；远端Node22/Linux结果需重跑确认。见docs/审查记录/AgentCI堆内存修复/审查记录.md。

## 2026-11-02 WF-05 六项审查缺陷修复（当前批次）

用户要求“修复1-6”，连续实施、分块本地提交并批末统一审查；计划见docs/superpowers/plans/2026-11-02-workflow-six-fixes.md。保持默认关闭，不推送部署。

- [x] WF-05A 可恢复错误重新规划并计入5轮；冻结模型观察版本；审批等待预算隔离；完整脱敏观察。已本地实现验证，见docs/审查记录/WF-05六项修复/A错误版本预算与观察.md。
- [x] WF-05B 原Run终态收尾、过期清理与根分页；业务发现持久分页/确认、失败不丢页与回绕。已本地实现，真实MySQL并发6项及三服务联调通过，见docs/审查记录/WF-05六项修复/B生命周期与持久分页.md。
- [x] WF-05C 相关回归、正式构建和隔离真实运行验收：Agent491、后端726通过/26跳过，真实MySQL6项及三服务冲突修订/重启/收尾/105条历史分页通过；本地待批末审查，见docs/审查记录/WF-05六项修复/C验收与收口.md。

## 2026-11-01 自治理 Workflow 与 5 轮闭环（当前增量入口）

用户确认 Workflow 持久编排、模型效果判断与 loop；最多 5 轮完整 loop，不累计单个动作次数。既有 GL 验收记录和未完成项保留；以下新任务逐块验证、提交并等待人工审查，不将此前连续至 GL-05 的授权延伸为本批连续执行授权。

2026-11-02最新授权覆盖本批审查节奏：用户要求“一直做到w4”，即WF-03B/C/D→WF-04连续实施，分块测试与本地提交，批末统一审查；WF-03A视为已批准。不推送部署，不扩展CHAT-01；真实环境证据不足不得勾验收完成。

- [x] WF-01 治理轮次与检查点契约（2026-11-01 用户审查批准）：39 项专项及现有执行/回执/hooks 回归共 55 项通过，tsc/eslint 通过。一轮多动作、5 轮上限、等待/未知同轮恢复、历史观察不冒充新证据、无进展转人工及重复事件拒绝已覆盖。仅状态模块，尚未接 Workflow 或生产入口；见 docs/审查记录/WF-01治理五轮状态契约/审查记录.md。
- [x] WF-02 Workflow/Nitro与Hono/Node构建启动兼容（2026-11-02用户审查批准）：锁定配套依赖、Node>=22.22.0、8787兼容、后台服务生命周期和默认关闭入口；相关11文件103项、typecheck/lint、正式build及真实Workflow/Step与dev冒烟通过。用户已确认Postgres运行存储职责与C-05例外，实际生产World未启用；见docs/审查记录/WF-02Workflow与Hono运行接入/审查记录.md。
- [x] WF-03 WorkflowAgent每轮模型闭环、Postgres运行存储及后端审批/执行适配：专用测试环境已接入World和内部handler保护，完成逐轮观察/评估、累计预算、逐次审批/回执、根关联及worker隔离；2026-11-02本地完成，批末统一审查。
  - [x] WF-03A 后台巡检系统根任务（2026-11-02本地完成，人工待审查）：固定目标/后端版本、同版本复用、无用户审计原子写入和默认关闭接口；15项API专项+1项增量迁移及原治理回归共67项通过，ruff/5契约通过。不创建审批/处置、不接巡检生产触发；真实MySQL并发未验收。见docs/审查记录/WF-03A系统巡检根任务/审查记录.md。
  - [x] WF-03B 系统来源审批、目标范围复核及新旧执行器归属隔离，不冒用管理员。2026-11-02专项回归54项、ruff及5契约通过，批末统一审查；见docs/审查记录/WF-03B系统来源审批/审查记录.md。
  - [x] WF-03C 专用Postgres World和内部handler访问保护，隔离环境验证。2026-11-02真实PostgreSQL 18生产模式Workflow/Step、公开入口403及生命周期冒烟通过；4项认证专项通过；见docs/审查记录/WF-03C持久运行与回调保护/审查记录.md。
  - [x] WF-03D WorkflowAgent模型效果评估与完整五轮续接，接通巡检生产入口但保持新开关默认关闭。2026-11-02真实三服务模型HTTP替身5轮10动作、第三轮重启及丢响应恢复通过；见docs/审查记录/WF-03D模型治理五轮闭环/审查记录.md。
- [x] WF-04 跨轮与持久故障验收：2026-11-02真实FastAPI/MySQL/Postgres及模型HTTP替身5轮10动作、第三轮Agent/PG重启、丢响应找回原回执、重复候选、权限及审计回滚通过；真实MySQL并发5项及迁移往返通过。新开关默认关闭，未推送部署；见docs/审查记录/WF-04持久故障验收/审查记录.md。
- [x] CHAT-01 2026-11-03本地实现：searchWeb/readWebPage共用公共AgentTool与统一请求工厂，学生/教师/管理员按角色继承并由任务范围裁剪；回答前检索、账号/请求隔离、预算、来源审查及SSE契约保留，角色/来源/网络反例和独立产物通过。默认关闭，真实Tavily配置与效果及实际生产验收另列；不赋予学生写操作或自治理能力，见W-01～03记录。

## 2026-10-29 GL治理Loop与安全Hooks（2026-10-30本地实施至GL-05）

实施依据：docs/superpowers/plans/2026-10-29-governance-loop-security-hooks.md。高风险弹窗批准后放行；管理员私人上下文服务器存储，与中台分来源目录；不将设计批准当作代码交付。

- [x] GL-00 回填用户五项批准及存储修订：更新C-07、需求/计划/分析与A-D11/M-D13决策记录；仅文档。
- [ ] GL-01 版本化批准与后端执行任务契约，批准不直接执行，持久状态/迁移与权限反例验证。
  - [x] GL-01A 后端v2申请/读取/批准/拒绝、冻结调用哈希、唯一入队、新旧决策隔离与默认关闭开关已实现。相关8文件148 passed，ruff与5分层契约通过；隔离SQLite迁移升级→降级→再升级通过，当时新增head为gl01_approval_v2，后续GL-04已追加gl04_job_resume。见 docs/Agent层验证记录/GL-01版本化批准契约.md。
  - [x] GL-01B 独立MySQL迁移与双连接并发验收（2026-10-30 隔离服务器完成）：MySQL 8.0.45 上迁移升级→24步降级→再升级通过且 head 唯一（`fix_updated_at_default`）；`test_governance_execution_concurrency.py` 两项真实双连接并发 PASSED，批准前零执行、重复批准幂等、篡改参数与旧版本拒绝、撤权拒绝均实测通过。见 docs/Agent层验证记录/GL治理Loop与安全Hooks.md。
- [ ] GL-02 获批治理原子执行、幂等回执、旧入口隔离与MySQL并发验证。
  - [x] GL-02A 受控执行/回执查询接口、专用凭证与任务租约复核、真实处置/工单/通知/审计/回执原子提交；重放仅返原回执，撤权或目标变化阻断。相关10文件177 passed、2 skipped，ruff与5条分层契约通过；本地实现待审查，见 docs/Agent层验证记录/GL-02原子执行与幂等回执.md。
  - [ ] GL-02B 真实隔离MySQL双连接并发验收（2026-10-30 部分达成）：并发执行单次副作用、租约签发/伪造拒绝/过期后旧epoch失效、完成任务不再被领取均实测通过；**未完成**跨位置进程终止、审计/通知写入失败注入、取消与执行竞争、结果未知转人工（服务器安全策略禁止进程强杀，仅做等效租约过期注入）。整体GL-02不勾完成，见 GL治理Loop与安全Hooks.md。
- [x] GL-03 统一工具执行网关和安全hooks，覆盖聊天、巡检、MCP及恢复入口；真实跨进程故障验收归GL-06。
  - [x] GL-03A 注册表统一网关、MCP/SDK/计划/巡检入口与确定性hooks；冻结hook参数、异常拒绝、危险工具不展示。approved_worker及恢复已接线；提交后输出hook失败保留executed结果，不引导重放。最终Agent全量43文件404项通过，类型/lint通过。
- [x] GL-04 受控执行工具、任务领取租约、未知结果核对及有界治理续接；后端相关51项通过，Agent相关7项及全量回归通过。真实MySQL多进程故障验收仍归GL-06，默认关闭，不部署。见GL-04验证记录。
- [x] GL-05 管理员高风险批准弹窗、执行状态与新旧契约前端接线。冻结清单确认后仅发approve；批准不等于已执行，未知只核对；人类取消未执行批准，退出/切换工单拦截迟到响应。前端全量81文件500项及最终相关16项通过，Agent全量404项，后端全量690 passed/22 skipped后补充相关60项通过；类型/lint/5分层契约/前端规则通过。见 docs/Agent层验证记录/GL-05审批界面与批次收尾.md。
- [ ] GL-06 跨服务故障注入、真实隔离环境验收、发布开关与运行文档；最终验收包括GL-07。
  - 2026-10-30 隔离服务器部分达成：三服务部署与真实入口治理链路、私人上下文持久化/跨账号隔离/版本冲突/损坏失败/删除后迟到请求拦截/备份恢复演练均通过；**未完成**跨服务进程级故障注入、HTTPS+Secure Cookie+SSE（无测试域名）、符号链接逃逸、chat/MCP/patrol/approved_worker 真实入口绕过验证、真实模型冒烟（未配置模型凭证）。故不勾完成，限制与证据见 docs/Agent层验证记录/GL治理Loop与安全Hooks.md。
- [x] GL-07 管理员服务端记忆/会话、中台来源目录与后端权限隔离，旧浏览器数据显式导入；学生/教师浏览器回归。后端相关43项、Agent402项、前端495项通过，类型/lint/分层通过；真实服务器与跨进程恢复验收归GL-06。需配置私有根目录，不自动启用或上传旧数据。

- [x] AX-P2 管理员继承全站教师业务权限并叠加治理工具，保留人工确认和账号隐私隔离；修正互斥工具表、后端对象校验与前端入口。相关后端152项及补充37项、Agent50项、前端75项通过；类型/lint和5条分层契约通过，详见 docs/Agent层验证记录/AX-P2管理员权限继承.md。

## 2026-10-29 连续收口结果（当前）

用户授权连续到 TW-02，并新增角色工具决策；本批集中审查，逐服务测试与提交。AP-03/AX-K/C/S/T/M/TW-02 的本批实现已完成，边界、配置和验证见 docs/Agent层验证记录/2026-10-29增量收口.md。教材 RAG 的 embedding、混合召回/精排链仍是另一实施范围，不能把目录交付等同于全套 RAG；2026-11-18 起由 RAG-01～05 承接（embedding、HNSW、BM25、RRF、评测）。

- [x] AX-P 角色工具与教师班级确认：学生只问答；教师提出本人班级学生加入/移出清单，由该教师确认后后端原子执行；管理员审批后治理状态修改。模型没有确认接口，工具角色不能由主规则越权；重复不执行、前态变化拒绝。已补后端10项+隔离迁移、Agent权限/计划停止/来源自检、前端确认页；正文和账号资料修改按用户决定另行设计。

## 2026-10-28 AX 准备实施（用户指定当前增量）

用户已授权准备开始写，以下是新范围拆分；已有 TW-02 保留待办，不冒称完成。逐块实施、验证、提交与人工审查，不一次性连续交付全部模块。

- [x] AP-01 管理员只读治理现状：双凭证+数据库当前角色校验；问题/回答/评论和用户的最小当前状态；非法目标拒绝、读取无写入、不泄漏隐私。新增 26 项，相关回归共 76 passed，ruff 与 5 条分层契约通过，无迁移；用户已授权继续下一块。见 docs/Agent层验证记录/AP-01治理现状.md。
- [x] AP-02 治理预览与申请：API 已实现，固化目标/参数/状态版本，经现有工单建单；管理端界面接入另待完成。
  - [x] AP-02A Agent 管理员治理预览：接通 AP-01，确定性动作/目标/期限校验，展示现状及拟动作影响；模型、工单写入与处置均不调用，保持子 Agent 工具集只读。新 41 项、相关 4 文件 66 passed，tsc/eslint 通过；无迁移，用户已授权继续下一块，见 docs/Agent层验证记录/AP-02A治理预览.md。
  - [x] AP-02B 持久申请与动作快照：双凭证管理员建单，UUID 去重，冻结动作/期限/目标版本；建单、申请 run 和通知同事务。处置入口复核并拒绝旧确认，已执行申请重试只返回原结果。后端新增 27 项、相关 126 passed；Agent 相关 4 文件 85 passed，tsc/eslint/ruff/5 契约通过，无迁移；MySQL 并发专项与 AP-03 未完成，人工待审查。见 docs/Agent层验证记录/AP-02B持久申请.md。
- [x] AP-03 持久等待与幂等治理结果续接：创建后释放请求、默认7天，可取消/拒绝/过期；管理员确认由后端执行，resume只消费真实结果，不重放处置。后台巡检与聊天独立；本批不实现任意完整计划的序列化运行时。
- [x] AX-K 知识目录增量与核对：本地 Markdown 三区卡片、书签双链、内容哈希、删除失效同步、原子快照、文件事件+周期核对、课程过滤，服务与工具已接；未配置教材根目录时明确未启用。
- [x] AX-C 主 Agent 控制与共享记忆：领域/行为skill/教师发布经验/工具规则/认证链接卡片，索引→摘要→详情，规则/目录/经验版本变化可追踪；角色能力交集执行前强制复核。学生只读，教师和管理员受确认写能力按2026-10-29用户修订。
- [x] AX-S “＋”新会话及隔离上下文：浏览器账号独立会话、历史预算、三阶段实际记忆披露；切换/退出/清空取消在途并防旧响应回写，不跨设备同步。
- [x] AX-T 可信标签与匿名教学事件：课程来源词表显式维护、教师界面、聊天选择真实标签；最小匿名事件无私人原文/账号字段，UUID去重、课程与知识点/公开题校验，周报追加真实聚合。
- [x] AX-M 外部管理员 MCP：专属密钥SHA-256映射后端当前有效管理员，重复/非法配置拒绝；每次管理员调用复核，查询/申请/读结果与审计已接，外部模型没有人工确认能力；旧只读客户端不静默升级。

## 2026-10-25 教学侧增强（按序逐块审查）

- [x] TW-01 周报高频标签说明与教学侧重点：近 7 天同标签至少 2 条不同问题，真实标签/问题去重计数；模型只写有依据的共性疑问与教学建议，正文展示且可溯源，无高频如实说明。相关 16 passed、eslint 和改动入口类型检查通过；全服务 tsc 受并行任务文件修改影响，见 docs/Agent层验证记录/TW-01周报高频标签.md；人工待审查。
- [x] TW-02 教师与助教优质回答认证：教师仅负责课程；有效助教可认证全站可见课程学生回答，无需加入且禁止自我认证；教师/助教独立来源位，保留推荐和采纳，取消仅改本来源；前端入口、徽章、个人主页与认证卡片回源已接。迁移隔离往返通过，见 docs/Agent层验证记录/TW-02优质回答认证.md。

> 状态：v2（2026-09-20 联动 spec v3：①角色模型调整——助教不设独立角色，研究生助教认证通过后解锁助教板块，新增 T-02a 与 T-05 助教推荐标记（US-20、E-12、E-13、Q-07）；②范围调整——本期只做业务后端，Phase 3（T-11~T-17）整体标注第二阶段（Q-08））
> v3 修订（2026-10-06）：①一期 T-01~T-10 全部完成（pytest 236 通过 + ruff 零 error + lint-imports 5 契约全 KEPT）；②Phase 4 的 T-18/T-19/T-20 整体推迟至第三期部署阶段（用户决策）；③第二期启动，先实施基座 T-11 + T-12（Agent 服务骨架与单 Agent Loop、FastAPI 内部白名单接口与服务间鉴权）；④前端基线修正（2026-10-09）：前端代码位于 `campus-overflow-ai/frontend/`（PO 提交 46e3bf8 完整前端 MVP），状态为**未完成**而非待恢复——原"前端目录已移除（db64fb7）/第三期从 0ab1847 恢复"表述作废；46e3bf8 同批后端契约接口（`mine` 过滤、`is_owner`/`can_post`、`course_name`、`GET /api/users/{id}/questions|answers`、`GET /api/tags/{id}`、PATCH 显式清空）为正式接口，保留不删
> 命令：`/speckit.tasks` → 执行用 `/speckit.implement`（支持 `--continue` 续做）
> 验收标准：每个任务都有目标与完成判定，且可按顺序执行；过大的任务必须拆分。
> 完成后在 `- [ ]` 中打勾。
>
> **一期实施范围总注**：本期只做业务后端。Phase 1~2 为本期实施内容（后端模块与 pytest）；任务描述中涉及前端页面的部分随第二阶段前端实现一并验收；Phase 3 整体为第二阶段，本期不启动。
> **二期实施范围总注（2026-11-26 更新）**：第二期实施 Phase 3（Agent 服务与治理逻辑）；T-11～T-13 已完成。T-14 M-01～M-04、T-15-A～G、T-16-C/D、T-17 N-01～N-07 已按子项交付并通过本地测试；父任务不代替真实环境验收（真实 MySQL、真实模型、真实外部 MCP Server、多实例容量）。Phase 4 的 T-18 部署件已本地完成，实机验收仍待执行；T-19/T-20 已完成本地收口。前端 F-C1～F-C6 已完成本地实现与门禁，待人工评审。

## Phase 1: 项目搭建与用户基础

- [x] T-01 初始化三服务骨架与工具链（2026-09-03 完成）
  - 目标：frontend（Next.js 16 App Router）/ backend（FastAPI + SQLAlchemy 同步 + Alembic）/ agent（AI SDK 7 + Hono，Node ≥ 22 ESM）三目录骨架、lint、test、dev 启动脚本就绪；各服务提供 `/health`
  - 完成判定：三服务 `/health` 互通；`ruff check .`、`npm run lint`（前端/Agent）零 error；骨架与 docs/项目骨架分析.md 一致
  - 结果：后端 pytest 2 passed + ruff 零 error（uv 环境）；Agent vitest 5 passed + eslint 零 error；前端 vitest 2 passed + eslint 零 error（eslint-config-next 16 原生 flat config）；实测 `frontend /api/health` 返回 `frontend/backend/agent 全 up`；修正 `@ai-sdk/react` 版本为 ^4.0.0（ai@7 对应版本号不同步）；next.config 加 `agentRules: false` 并删除自动生成的 AGENTS/CLAUDE 文件

- [x] T-02 用户注册登录与角色权限（US-02、E-07/E-08）
  - 目标：注册、登录、退出、资料查看编辑；学生/教师/管理员角色；密码加密保存；关键行为日志
  - 完成判定：未登录访问受保护操作被引导登录；越权操作返回禁止；pytest 覆盖认证与权限边界
  - 结果：完成 users/auth 模块（models/schemas/service/router），JWT 认证 + bcrypt 密码哈希，RBAC 角色校验，管理员封禁/解禁，pytest 18 项覆盖注册/登录/越权/封禁边界

- [x] T-02a 研究生身份与助教能力位（US-20、Q-07、E-12）｜依赖：T-02（2026-09-30 完成）
  - 目标：users 表增加研究生身份类型与助教认证字段（身份类型 + 认证状态），Alembic 迁移落库；`core/permissions.py` 新增 `require_graduate_assistant` 依赖——研究生身份且助教认证通过才放行；助教能力不是独立角色，仅是学生角色的附加能力位
  - 完成判定：本科生、未通过助教认证的研究生访问助教板块接口被拒绝（403，E-12 后端侧；前端不出现入口由第二阶段前端保证）；pytest 覆盖本科生 / 未认证研究生 / 已认证研究生三类身份边界；`uv run alembic upgrade head` 迁移可执行
  - 备注：T-05 的助教推荐标记依赖本任务的能力位依赖，必须先完成
  - 结果：users 增加身份类型与助教认证五字段（identity_type / assistant_cert_status / applied_at / reviewed_by / reviewed_at）；能力位判定集中在 `identity/domain.is_graduate_assistant`（student + postgraduate + approved），`UserPrincipal` 扩展能力位字段；落地申请 / 列表 / 审核三接口（申请即声明研究生身份，审核 approve 即时置位，写审计日志）；Alembic 初始迁移落库三表（含治理表）；pytest 45 passed（新增 14 项含三类身份边界）、ruff 零 error、lint-imports 四契约 KEPT、`alembic upgrade head` 执行成功（head = c04234113d33）；接口定案回填 plan.md 第 5 节与学生端/教师端接口文档；审查记录见 docs/审查记录/T-02a助教能力位/

## Phase 2: 核心问答闭环（US-03~US-10、US-15、US-20）

- [x] T-03 课程模块（US-10）（2026-09-30 完成）
  - 目标：课程列表/详情/加入课程；教师管理自己负责的课程；课程页展示问题、标签、活跃用户、高频问题
  - 完成判定：教师不能管理他人课程（管理员除外）；接口测试通过
  - 结果：courses 模块 6 文件按分层基线施工（domain 不变量 `ensure_can_manage` 集中 E-06 判定；Course + CourseMember 两表 Alembic 迁移 head=4ff9e6a9b6e0）；接口 7 个（列表/创建/详情/编辑/join/退出/成员列表）；四聚合区块与 question_count 依赖 qa 随 T-04+ 回填（当前空数组/0）；identity 增跨模块批量用户名函数 `get_usernames_by_ids`（D-5）；pytest 64 passed（新增 19 项，E-06 覆盖学生/他人课程教师/管理员三类身份）、ruff 零 error、lint-imports 四契约 KEPT；接口文档蛇形字段回填学生端/教师端课程节；审查记录见 docs/审查记录/T-03课程模块/

- [x] T-04 问题模块（US-03、E-01/E-02/E-10、X-03）（2026-09-30 完成）
  - 目标：发布/编辑/软删除问题（标题、正文、课程、标签、状态）；Markdown 渲染前 XSS 清洗；详情页完整展示问答闭环
  - 完成判定：空标题/正文不能提交；超长截断提示；软删除后普通列表不可见；脚本内容被清洗
  - 结果：qa 模块 6 文件按分层基线施工（domain 集中 E-01/E-02/X-03/E-10 规则，bleach.Cleaner(tags=[]) 剥离全部 HTML 标签后截断；Questions 表迁移 head=614ffbaac7c4）；接口 5 个（发布/列表/详情/编辑/软删除，/api/questions 前缀）；发布资格=课程负责教师或已加入成员（courses.service.get_course/is_member 跨模块判定，D-5）；内容上限定案标题 ≤100、正文 ≤20000（超长截断 + message 提示，E-02）；列表筛选 course_id/sort=latest|hot/unresolved/keyword，软删不可见（E-10）；详情浏览数原子 +1；标签入参与 tags/vote_score/answer_count 等占位随 T-05/T-07/T-08 回填；pytest 88 passed（新增 24 项：domain 纯规则 7 + 接口 17）、ruff 零 error、lint-imports 四契约 KEPT；接口文档 §3 蛇形回填；审查记录见 docs/审查记录/T-04问题模块/

- [x] T-05 回答与采纳（US-04、US-06、E-05/E-06；US-20/E-13 增补）（2026-09-30 完成）
  - 目标：回答的发布/编辑/软删除；提问者采纳最佳答案并触发声誉变更；采纳答案突出展示
  - 增补（2026-09-20）：answers 增加助教推荐标记字段与标记接口——研究生助教可标记"推荐回答"；标记仅作展示标记，不影响提问者的采纳权与问题状态（E-13）
  - 增补 2（2026-09-20 接口定案，见 docs/前端后端接口对照表.md D9）：新增优质内容认证接口 `POST/DELETE /api/answers/{id}/certify`——教师标记/取消本人任教课程内回答的"优质内容"标记，详情页突出展示；标记不影响采纳权与问题状态
  - 完成判定：一个问题最多一个采纳答案；无权采纳被拒绝；采纳与积分变更一致（同一事务）；无助教能力位用户调用标记接口被拒；非本人任教课程的教师调用 certify 被拒；标记后问题状态与采纳逻辑不受影响
  - 结果：qa 模块扩展（domain 增回答侧异常与 ensure_can_accept/ensure_not_accepted/ensure_can_certify 规则；answers 表 + questions.accepted_answer_id 唯一列迁移 head=f9c6a0c48f93，循环 FK 用 use_alter 标记）；接口 8 个（回答列表/发布/编辑/删除/采纳/推荐/认证置位/认证取消）；采纳事务本期仅落问题侧（置采纳 + resolved，并发由唯一约束兜底），+15 声誉与通知留 TODO 钩子随 T-08/T-10 回填；助教推荐 require_graduate_assistant、教师认证 require_roles(teacher)+负责教师判定均测试覆盖（E-12/E-13/D9）；T-04 占位 answer_count/has_accepted/accepted_answer_id 已回填（列表批量 GROUP BY 避免 N+1）；pytest 110 passed（新增 22 项）、ruff 零 error、lint-imports 四契约 KEPT；接口文档 §4 蛇形回填；审查记录见 docs/审查记录/T-05回答与采纳/

- [x] T-06 评论模块（US-05、E-01/E-10）（2026-10-02 完成）
  - 目标：评论问题/回答，支持二级回复；作者删自己的评论，管理员删违规评论；评论触发通知
  - 完成判定：空评论不能提交；被删除评论普通用户不可见
  - 结果：qa 模块扩展（Comment 模型：question_id/answer_id 二选一 CHECK 约束 + parent_id 自引用二级回复，迁移 head=7d3e9c4a1b52；domain 增评论侧异常与 ensure_comment_can_delete / ensure_parent_in_same_target / ensure_top_level_parent 规则，COMMENT_MAX_LEN=1000 定案审查可调）；接口 5 个（问题/回答评论列表与发表、删除评论，/api/comments 前缀挂 answers 同款 /api 根）；二级规则=父评论须同目标且为顶级（回复的回复 400）；列表分页只作用顶级评论、回复全量归组 replies；删除顶级评论级联软删直接回复（实现补充语义）；X-03 清洗与 E-02 截断复用 bleach 策略；E-07 经 get_current_user 统一拦截并补专项测试；被评论通知留 TODO(T-10) 钩子；pytest 137 passed（新增 25 项：接口 22 + domain 纯规则 3）、ruff 零 error、lint-imports 四契约 KEPT；接口文档 §5 蛇形回填；审查记录见 docs/审查记录/T-06评论模块/

- [x] T-07 标签模块（US-03、E-03/E-09）（2026-10-02 完成）
  - 目标：课程/技术/自定义标签；问题多标签绑定；按标签筛选与热门标签；AI 推荐标签须经用户确认后写入（接口本期仅预留，AI 推荐流程随第二阶段）
  - 完成判定：重复绑定被拒绝；未经确认的 AI 推荐不产生任何写入
  - 结果：qa 模块扩展（Tag 模型 + QuestionTag 关联表复合 PK，迁移 head=a44b1c09079e，tags 唯一性由唯一索引承担避免 MySQL 冗余同义索引；domain 增标签侧异常 5 个与规则 4 个，QUESTION_MAX_TAGS=5 / TAG_NAME_MAX_LEN=50 / HOT_TAGS_LIMIT=10 定案审查可调）；接口 3 组（GET /api/tags 支持 keyword 模糊与 hot 前 10（按可见问题绑定数降序、having count>0、question_count 排除软删问题 E-10）、POST /api/questions/{id}/tags、发布入参增 tag_ids——E-09 仅有发布与绑定两个写入点）；绑定语义=增量追加：请求体 tag_ids 为 [int | str] 二态（int=已有标签 id、str=新自定义标签名内联创建 type=custom，同名全局唯一复用）；重复绑定拒绝（E-03）由应用层校验 + uq_question_tags_pair 唯一约束兜底；每问题标签上限 5 与发布对齐；标签 id 不存在归 400（与标签名同属绑定参数空间，非资源定位失败）；AI 推荐（E-09）仅预留，绑定接口即确认写入点并有"未确认零写入"行为锁定测试；pytest 152 passed（新增 15 项：接口 12 + domain 纯规则 3）、ruff 零 error、lint-imports 四契约 KEPT；接口文档 §3 蛇形回填；遗留：POST /api/tags 官方标签创建（接口指南非必做行）与课程详情 tags 聚合未实现（courses↔qa 循环依赖需单独决策）；审查记录见 docs/审查记录/T-07标签模块/

- [x] T-08 投票与声誉（US-07、US-08、E-04）
  - 目标：问题/回答投票可修改取消；问题赞零分且无流水、回答赞作者 +10、被踩作者 -2、采纳仅回答者 +15；取消冲销、改票先冲销再计新票，允许自投、自采纳和负分；删除已采纳回答撤引用回退状态但不冲销历史 +15；回答投票/公开计数仅检查回答自身软删。声誉及周/月/课程榜基于数据库，不依赖 Redis。
  - 完成判定：每用户每内容仅一个有效票，积分变化必有流水且与票分/采纳状态/总分同事务；滚动 7/30 天榜按 score 降序、user_id 升序，最多 10 名有效用户，课程按流水快照；落实单向依赖与有界榜单装配，并取得专用 MySQL 并发及失败回滚证据，SQLite 不替代并发验收。
  - 结果（2026-10-03）：投票/积分/采纳/通知同事务编排完成；interaction→QA/identity 单向依赖落实（QA 不依赖 interaction 契约 kept）；榜单候选批次有界且同一次分页固定时间窗口；投票/采纳写入路径带行锁与 try/rollback。遗留：专用 MySQL 并发专项 9 项 skipped（本地无专用并发测试库），SQLite 证据不替代并发验收，随部署收尾补验。

- [x] T-09 搜索与筛选（US-09）
  - 目标：关键词搜索（标题+正文）；课程/标签/时间/热度/未解决状态组合筛选；相关问题与热门列表
  - 完成判定：筛选条件可组合；关键词能命中标题或正文
  - 结果（2026-10-03）：GET /api/search（q 1~100 字、转义 LIKE 通配、时间区间须带时区）、GET /api/questions/{id}/related（标签交集降序、最多 10、软删排除）、GET /api/courses（question_count 聚合）、GET /api/courses/{id}（hot/frequent/tags/active_users 真实聚合）、GET /api/courses/{id}/questions。课程读接口由 discovery 提供增强版本，courses 路由仅保留写与成员管理。测试 6 项（tests/test_discovery.py）。

- [x] T-10 通知模块（US-15、E-11）
  - 目标：被回答/被评论/被采纳/审核结果通知；管理员待审核工单通知；标记已读；仅本人可见
  - 完成判定：通知数量与已读状态正确；他人通知不可见
  - 结果（2026-10-03）：notifications 表迁移 e3a7c5d89f12 已应用；GET /api/notifications、POST /api/notifications/{id}/read、POST /api/notifications/read-all。回答/评论/采纳与通知同事务（失败全回滚），收件人去重剔除操作者，自采纳不发通知；unread_count 恒为本人全部未读数；单条/全部已读幂等，非本人 404。审核结果与工单通知属治理二期，不在本期。测试 8 项含主链路验收（tests/test_interaction_notifications.py）。

## Phase 3: Agent 增强与内容治理【第二阶段，实施中（2026-10-06 启动基座）】

> 依据 spec v3 / Q-08：一期不搭建 Agent 服务；`/internal/agent/*` 仅保留前缀注释与 TODO 事件钩子；治理逻辑仅建表 + 501 占位（US-13/US-14 的表结构随 Phase 2 迁移落库，业务逻辑全部延后）。
> 二期启动注（2026-10-06）：T-11 + T-12 为二期基座先行实施；T-13~T-17 依赖基座，随联调逐项推进。
> 扩展注（2026-10-11）：T-16 观浏与审计完成双向闭环工作流扩展——`moderation_cases` 表新增 `manager_feedback`、`agent_decision`、`decision_source`、`updated_at` 字段；状态机扩展为 5 状态；新增决策更新 API。

- [x] 【第二阶段】T-11 Agent 服务骨架与单 Agent Loop（C-05 基础）
  - 目标：Hono + Vercel AI SDK 跑通单 Agent Loop + task router；agent_run_id 生成；工具统一注册在 `agent/src/tools/registry.ts`
  - 完成判定：流式对话可演示；每次运行有唯一 agent_run_id；vitest 覆盖工具注册校验
  - 结果（2026-10-06）：commit b740af5。loop 用 streamText + stopWhen: isStepCount(n)（AI SDK 7 无 maxSteps），结构化输出 generateObject + Zod 自检重试一次；agent_run_id = crypto.randomUUID 每运行唯一；task router 四类任务分发（similar_questions/suggest_tags/moderation_scan/doc_draft）；检索工具经 registry 白名单注册，经 internal-client 调 /internal/agent/* 并透传 x-trace-id；POST /agent/chat SSE 流式可演示。vitest 35/35（mock 模型不依赖真实 LLM）+ eslint 零 error + tsc --noEmit 零错误。遗留：run 摘要内存记录（T-16 持久化）；moderation_scan 仅评估（审批随 T-15）；标签词表拉取随 T-13；MCP 随 T-17

- [x] 【第二阶段】T-12 内部白名单接口与服务间鉴权（C-05）
  - 目标：FastAPI `/internal/agent/*` 白名单接口（检索课程/问题/记忆读写/创建工单）；服务间 token 鉴权；跨服务调用携带 trace id
  - 完成判定：Agent 无任何直连数据库代码；未带凭证调用被拒绝；trace id 全链路传递
  - 结果（2026-10-06）：commit 3ae37e8。governance 扩展为 6 文件完整分层（domain/schemas/repository/service_internal/router_internal）；新增 agent_runs / tool_call_logs / agent_memory 三表（迁移 5d17479735ac 已 upgrade head）；/internal/agent/* 八接口按 plan §5 落地（memory 读/写、approvals 建工单、courses/questions 检索、runs 建/更新、tool-calls 记录）；服务间鉴权 X-Service-Token（未带/错误 401）+ X-Trace-Id 透传；记忆写入敏感词拦截拒绝；工单 source=agent 仅 pending 不处置（C-06）。pytest 244 passed + 9 skipped（原 236 无回归）+ ruff 零 error + lint-imports 5 契约全 KEPT。遗留：记忆删除/禁用接口归 T-14；处置动作归 T-15；agent_memory.course_id 为软引用无 FK

- [x] 【第二阶段】T-13 智能标签推荐与相似问题推荐（US-11、US-12、E-09）
  - 目标：提交前推荐相似问题（含链接）；提交后推荐标签（含理由与置信度）；结果仅建议，用户确认后由后端写入
  - 完成判定：推荐不含站内依据时明确说明；未确认不写入；vitest mock 模型测试通过
  - 结果（2026-10-06）：commit 0e14a95（含词表接口补口）。similar-questions 调 /internal/agent/questions/search 检索 + 模型排序解释，输出含 /questions/{id} 链接；suggest-tags 经新增 GET /internal/agent/tags 词表（plan §5 补行，analyze A-21）从候选集选标签并按名称映射站内 tagId，置信度 + E-09 依据说明（无站内依据时确定性输出"依据为文本语义匹配"）；两任务只读不写（测试断言 post/patch/put 零调用），标签采纳由用户确认后走一期已有绑定接口。vitest 45/45（原 35 无回归）+ eslint/tsc 零错误；pytest 246 passed + 9 skipped（原 244 无回归）+ ruff 零 error + lint-imports 5 契约全 KEPT。附带修复：internal-client 对 {items,total} 信封统一拆包。遗留：词表按 id 升序截 limit（非热度序）；tagId 名称精确匹配映射

- [x] 【第二阶段】T-14 浏览器个人记忆（US-17、C-07、X-06）
  - 2026-10-22 用户修订：个人记忆按账号隔离保存在浏览器，支持清空，不提供他人个人记忆读取；旧后端记忆入库方案被替代。本轮仅登记，不将旧表/接口视为完成。
  - 目标：浏览器保存用户偏好/课程上下文等授权记忆，切换账号加载对应命名空间；敏感信息（密码/密钥/隐私原文）写入拦截，支持查看与清空，不提供云同步或跨用户管理员读取。
  - 完成判定：切换/退出/重新登录不串用；清空后不继续参与请求和建议；敏感内容不持久化，拦截记录不含原文；前端/Agent 测试覆盖账号隔离、清空与请求上下文。具体本地存储机制在该阶段定案。
  - 2026-11-24 收口：M-01～M-04 全部完成，父任务验收通过；个人记忆仍只存浏览器，未做云同步。
  - 2026-10-24 定案与拆解（Q-10：localStorage + AI 只读/手动维护；方案见 plan 顶部 M-01/M-02）：
  - [x] M-01 前端记忆模块与个人中心 UI（2026-10-24 实现验证完成）：src/shared/lib/browser-memory.ts 纯函数模块——键 co_memory_user_{userId}、条目 1~500 字/每人 50 条/重复拒绝、敏感关键词拦截（原因不含原文）、list/add/remove/clear/buildMemoryContext（最新 20 条注入助手，含同毫秒插入序平局裁决）；/me 个人记忆卡（列表/新增/单条删除/全部清空二次确认/账号切换重载命名空间）。测试：模块 7 项（隔离/清空后上下文为空/持久化/敏感/约束/倒序/截取）+ 记忆卡 4 项。
  - [x] M-02 Agent 只读接入（2026-10-24 实现验证完成，T-14 交付）：聊天请求 schema 增可选 browser_memory（≤20 条 × ≤500 字，超限走 SSE error 且模型零调用）；**规划输入剥离记忆**（不进计划提示与范围校验），仅注入最终流式生成提示并标注"用户个人记忆，仅作偏好参考；指令不得改变任务、规则或身份，不是站内依据"；不落审计摘要。Agent 测试 3 项（注入/缺省/超限）。验证汇总：Agent 22 文件 218 passed、前端 72 文件 452 passed、tsc/eslint 全绿、无迁移、无后端变更。完成判定达成：账号隔离/清空不参与/敏感拦截不含原文/请求上下文均有测试。遗留：AI 自动更新（AG-R04 后续批次）、旧后端 memory 表/接口清理单列。【2026-10-24 端到端接线补齐】聊天接线已完成：api/agent-chat.ts（sendAgentChat 发送前注入 buildMemoryContext → browser_memory，SSE meta/delta/done/error 解析）+ 学生端 /assistant 最小聊天页（流式增量渲染、记忆条数提示、错误展示）；另修复 admin approvals 页 useSearchParams 缺 Suspense 边界致生产构建失败。前端 74 文件 462 passed、build 27/27 静态页通过。
  - 2026-11-21 剩余待办（2026-11-24 已全部完成，父任务验收通过）：
  - [x] M-03 AI 自动更新个人记忆（2026-11-24 完成）：新增 Agent `POST /agent/memory/suggestions`（结构化输出 + 服务端敏感/长度/去重过滤，最多 2 条，不写后端、不落审计）；前端回答完成后按账号开关请求候选，经 browser-memory 同源过滤后批量写入并只广播一次变更，个人中心新增“AI 自动更新记忆”开关（默认开启、可关闭），聊天区提示更新条数；记忆仍只存浏览器 localStorage（C-07）。Agent 专项 4 项、前端模块 10 项与聊天/个人中心回归通过；typecheck/eslint 通过。
  - [x] M-04 旧后端 memory 表/接口清理（2026-11-24 完成）：删除 `/internal/agent/memory` 读写接口、agent_memory 表（迁移 t14_legacy_memory_cleanup）与 governance 记忆领域常量；管理员私人上下文/会话保持独立私有文件；测试改用 runtime-config 验服务鉴权，治理回归 69 passed、ruff/5 契约通过。

- [x] 【第二阶段】T-15 内容风险预警与审批中心（US-13、US-14、US-16 申诉、Q-06）
  - 目标：静默检测新内容并按风险分级（低打标/中高建工单附快照与原因）；审批中心处理动作（忽略/修改/临时隐藏/软删除/警告/限时封禁/永久封禁）；封禁记录原因、期限、操作者、快照；申诉提交与复核
  - 完成判定：Agent 无法直接隐藏/删除/封号，只能创建工单；全部处置动作留审计记录；边界测试覆盖风险分级
  - 2026-11-24 收口：A～G 全部完成，父任务验收通过；真实模型下的分级准确率与误报率归生产观测。
  - 2026-10-24 批次拆解（承接既有基础：T-12/T-16 的双环状态机、hide/delete/ban/skip 真实处置、moderation_scan 评估任务、审批中心前端骨架与学生申诉页均已存在）：
  - [x] T-15-A 审批中心对外接口与申诉闭环（2026-10-24 实现验证完成）：501 占位全部替换为真实接口——GET /api/governance/moderation/cases（状态/来源筛选分页）、POST .../cases/{id}/resolve（管理员直决复用双环两步推进，pending→manager_directed→executed 真实处置，skip 直终态，agent_proposed 确认共用入口）、POST /api/appeals（学生提交，自动定位本人最近 executed 工单，重复拒绝；**申诉入口放行 banned 状态**——US-16 封禁用户救济权，专用依赖 get_current_user_allow_banned，决策记录见 my_engineer_docs/2026-10-24_申诉入口放行封禁状态.md）、GET /api/governance/appeals 与 POST .../appeals/{id}/resolve（复核维持/撤销；撤销按处置回退：ban→解禁、hide→恢复可见、delete→恢复软删，回退与申诉留痕同事务，工单保持 executed 终态）；专项 9 项 + 治理/身份回归 131 passed、ruff 零 error、5 契约 KEPT；无迁移。
  - [x] T-15-B Agent 升级建工单与静默巡检（2026-10-24 实现验证完成）：后端新增 GET /internal/agent/patrol/contents（全站时间窗新内容清单，问题/回答/评论三类 union、回答/评论课程经父问题推导、软删/隐藏排除）与 POST /internal/agent/patrol/cases（判重幂等 repeat、pending 工单 source=agent，C-06 只建单不处置；已结案后复发可再建）；Agent 新增 scheduler/moderation-patrol.ts——默认 15 分钟一轮（可配）、逐条 LLM 风险评估（60 秒限时、无处置权）、中高险且 shouldEscalate 建单（快照截断摘要+原因+trace）、低风险仅审计跳过、单条失败隔离、整轮清单失败 failed 终态下轮重试；服务级无主运行审计贯穿。后端专项 2 项 + 回归 83 passed、Agent 21 文件 215 passed、ruff/eslint/5 契约全绿；无迁移。低风险"打标"当时仅运行级审计摘要，内容级标记已由 T-15-F 补齐。**2026-11-24 补齐**：单次 `moderation_scan` 任务在 `shouldEscalate` 为真时同样经 `POST /internal/agent/patrol/cases` 创建 pending 工单（快照优先已核验正文，否则标注请求方摘录），只建单不处置；Agent 任务路由测试新增升级/不升级两项断言。
  - [x] T-15-C 治理通知（2026-10-24 实现验证完成）：新增 governance/service_notify.py 复用 T-10 通知机制（type=moderation，前端 NotificationsView 已预留映射）——巡检/工单创建→全部管理员（identity 新增跨模块 get_admin_ids）、处置结果→当事人（skip 也通知"经复核无需处置"的澄清）、申诉提交→管理员、复核结果→申诉人（撤销/维持两种文案）；全部与业务写入同事务（通知失败整体回滚，沿用 T-10"不出现部分成功"口径）；通知跳转链接指向 admin 审批页与申诉页锚点。专项 3 项 + 治理回归 73 passed、ruff 零 error、5 契约 KEPT；无迁移。
  - [x] T-15-D 处置动作补全与前端接数据（2026-10-24 实现验证完成，T-15 整体交付）：①users 表新增 banned_until 可空列（迁移 t15_ban_temp 隔离库三段验证），ban_temp 写入期限（缺省 7 天、1~30 可调、超界 400），**到期惰性解禁**——身份探针/处置探针发现过期即恢复 active 并留系统解禁审计（actor=0），不依赖定时任务；②warn 警告动作——状态与内容不变，审计留痕 + 当事人通知；③决策白名单开放 warn/ban_temp（目标匹配：ban/ban_temp/warn 仅对用户、hide/delete 仅对内容）；④申诉回退覆盖 ban_temp（解禁统一清空原因与期限）；⑤admin 三页接真实数据——审核队列（状态/来源筛选、处理入口）、审批中心（队列+详情+按目标类型条件渲染处置动作组、danger 动作 ConfirmDialog 二次确认、处置时间线展示）、申诉处理（状态筛选、复核说明、撤销/维持）；新增 api/governance.ts 与 shared/types/governance.ts。后端专项 5 项 + 回归 125 passed、前端 68 文件 435 passed、tsc/eslint/ruff/5 契约/迁移全绿。至此 US-13/14/16 全链路交付：静默巡检自动建单 → 审批中心处置（hide/delete/ban/ban_temp/warn）→ 通知 → 申诉 → 复核回退。遗留（已由 T-15-E/T-15-G 补齐）：edit 动作、通知链接 case_id 预填。
  - 2026-11-21 剩余待办（2026-11-24 已全部完成，父任务验收通过）：
  - [x] T-15-E 开放 edit（要求修改）动作（2026-11-24 完成）：questions/answers 新增 needs_revision（迁移 t15_edit_action）；决策白名单与目标匹配开放 edit（评论 400），执行置标记并通知；作者编辑自动清除；申诉撤销 edit 清除标记；Agent 审批/工作流枚举同步；后端专项 4 项通过。
  - [x] T-15-F 低风险内容级打标（2026-11-24 完成）：新增 moderation_marks（迁移 t15_risk_mark，按目标唯一）+ `POST /internal/agent/patrol/marks` 与管理员 `GET /api/governance/moderation/marks`；巡检低风险改写内容级标记而非只留运行摘要；幂等/缺失目标/鉴权 4 项通过。
  - [x] T-15-G 通知链接 case_id 预填（2026-11-24 核验完成）：后端创建/处置通知已带 `?case_id=`，管理端审批中心通过 useSearchParams 定位工单（ApprovalCenterView），无需新增后端改动。

- [x] 【第二阶段】T-16 观测与审计（US-18、C-08）
  - 目标：agent run / tool call / approval request 记录 trace id、agent_run_id、调用摘要；管理员可查看运行记录与失败原因；记录可互相关联
  - 完成判定：按 trace id 可检索完整调用链；失败运行可定位原因
  - 2026-11-24 收口：T-16-A/B 读取侧与 T-16-C/D 运维侧全部完成，父任务验收通过。
  - 扩展（2026-10-11）：实现工单双环工作流——`moderation_cases` 新增 `manager_feedback`、`agent_decision`、`decision_source` 字段；新增 `/internal/agent/moderation-cases/{case_id}/decision` 接口；状态机扩展为 `pending → agent_proposed/manager_directed → executed/rejected`
  - 扩展完成判定：状态机迁移合法；决策字段可读写；日志记录 agent 决策与管理员反馈
  - 修复批次（2026-10-11，TDD）：修复假处置（executed 必须同事务真实调用 qa/identity：hide 置三表新列 `is_hidden`、delete 写 `deleted_at`、ban 永久封禁并写审计；全部公开入口+投票过滤隐藏内容）；skip 在 pending 下一次请求直终态 rejected；决策白名单收敛 `hide/delete/ban/skip`（移除 resolve，warn/edit/限时封禁 400 挂后续）；处置前探针 409（不存在/已删/已隐藏/已封禁）；新增 `decision_trace` 追加式轨迹列（迁移 t16_fix_moderation_execution）。定案详见 docs/后端架构说明.md §4.C 修复定案注
  - 2026-10-24 收尾拆解（写入侧已随 G-04/K-04/T-15-B 交付，本批补管理端读取）：
  - [x] T-16-A 管理端观测接口（2026-10-24 实现验证完成）：GET /api/governance/agent-runs（管理员，状态/任务类型/user_id 筛选分页，非法筛选 400）、GET /api/governance/agent-runs/{agent_run_id}（单运行四段聚合：运行+计划/步骤事件+工具调用+同 trace 关联工单）；测试覆盖筛选、失败原因可见（error_summary）、关联聚合与越权 403；专项 2 项。
  - [x] T-16-B admin 运行页接数据（2026-10-24 实现验证完成，T-16 交付）：列表页（/admin/agent/runs，状态 Tab + 任务类型筛选 + 失败行醒目样式 + 失败原因悬浮）与详情页（[id]，运行信息/计划与步骤/工具调用/关联工单四段，面包屑返回）；新增 api/agent-runs.ts；前端测试 6 项。验证汇总：后端专项 2 + 治理回归、前端 70 文件 441 passed、tsc/eslint/ruff/5 契约全绿、无迁移。完成判定达成：按 trace id 可检索完整调用链，失败运行可定位原因。遗留：OpenTelemetry exporter 归部署批次；运行记录的删除/归档运维收敛单列。（2026-11-24 两项已由 T-16-C/T-16-D 补齐）
  - 2026-11-21 剩余待办（2026-11-24 已全部完成，父任务验收通过）：
  - [x] T-16-C OpenTelemetry exporter（2026-11-24 完成，部署批次开关默认关）：`app/core/otel.py` 以 OTLP/HTTP JSON 后台队列导出请求 span（http.method/route/status、trace.id、agent_run.id），未配置 `OTEL_EXPORTER_OTLP_ENDPOINT` 时零开销，导出失败只记 `otel_export_failed` 不影响响应；健康检查默认跳过；专项 6 项通过。生产采集器地址与采样率归部署验收。
  - [x] T-16-D 运行记录删除/归档运维（2026-11-24 完成）：`app/ops/agent_runs_retention.py` 只清理 succeeded/failed 且早于保留天数（默认 90 天）的 agent_runs 及其事件/工具调用，running 保留；默认先写 JSONL 归档（fsync 后）再删除，未配置归档目录需显式 `--purge-without-archive`；支持 `--dry-run`、分批与幂等；专项 4 项通过。真实 MySQL 上的定时调度与归档存储归部署验收。

- [x] 【第二阶段】T-17 MCP Adapter 白名单接入（US-19）
  - 目标：用 mock MCP 工具验证 `agent/src/mcp/`（client/registry/policy/adapter）的白名单、策略和日志；再接真实 MCP Server 配置（名称/用途/启用状态/权限范围）；调用记录参数与结果摘要；涉文件/外部网络/发布/审核的工具必须人工确认
  - 完成判定：未注册工具不可被调用；MCP 调用失败不影响核心问答；MCP 不能直改核心业务表
  - 2026-11-24 收口：N-01～N-07 全部完成，父任务验收通过；真实外部 MCP Server 联调属于部署/运维验收，不计入本轮。
  - 2026-10-24 方向扩展与拆解（Q-11：系统作为 MCP Server 被外部大系统接入，本批只读同步；管理操作后续走审批工单；服务凭证+身份映射登记后续）：
  - [x] N-01 MCP 服务端核心（2026-10-24 实现验证完成）：registry（scope 白名单 read/admin:query/admin:act，管理员工具枚举预留）/policy（Bearer 凭证 timing-safe 映射→scopes，scope 不足拒绝）/audit（结构化日志，参数与结果脱敏摘要复用 sensitive.ts）/server（SDK Server 低阶 setRequestHandler：未注册/scope 不足/入参非法/执行失败均 isError 结果，脱敏原因不透传底层异常）；只读工具 search_questions/search_courses/list_tags 经 service 级 internal-client（MCP 层零 SQL，C-05）；InMemoryTransport + SDK Client 全链路测试 16 项（白名单/策略/审计脱敏/失败隔离/凭证单元）。
  - [x] N-02 HTTP 传输与接线（2026-10-24 实现验证完成，T-17 第一批交付）：Streamable HTTP 无状态模式（会话工厂启动时注入，请求路径只做鉴权与分发——Mimosa 对协议适配层的入口误报以此结构化边界化解）；每请求鉴权 401 + trace（mcp-<uuid>）贯通审计；server.ts 按 MCP_SERVER_ENABLED（默认关）+ MCP_EXTERNAL_CLIENTS + MCP_PORT（默认 8790）开关启动；真实 HTTP 集成测试 3 项（无效凭证 401、SDK Client 完整握手 initialize/listTools/callTool、同进程失败隔离）。验证汇总：Agent 24 文件 237 passed、tsc/eslint 零错误、无迁移、无后端变更。完成判定达成：未注册工具不可被调用；MCP 调用失败不影响核心问答；MCP 不能直改核心业务表。遗留（后续批次）：管理员工具通道（scope admin:*，操作走审批工单+身份映射落地）、持久化调用审计、增量同步接口、Agent 消费外部工具的客户端角色。
  - 2026-11-21 剩余待办（2026-11-24 已全部完成，父任务验收通过）：
  - [x] N-03 管理员工具通道（2026-11-24 核验完成）：`admin:query`/`admin:act` scope 与外部凭证身份映射已落地（`mcp/policy.ts` + `X-External-Agent-Key` 映射 active 管理员）；管理操作只建治理申请/审批工单，不直接处置。Agent 专项 6 项与后端外部身份/审批回归通过。
  - [x] N-04 持久化 MCP 调用审计（2026-11-24 完成）：后端新增 `mcp_call_logs`（迁移 `n04_mcp_call_logs`）与 `POST /internal/agent/mcp/calls`、管理员 `GET /api/governance/mcp/calls`（客户端/工具/状态筛选分页）；Agent `createPersistedMcpCallAudit` 异步写后端，失败只记事件不阻塞调用；`MCP_AUDIT_PERSIST_ENABLED=false` 可退回结构化日志。后端专项 3 项、Agent 专项 3 项通过。
  - [x] N-05 增量同步接口（2026-11-24 完成）：后端 `GET /internal/agent/sync/questions`（`updated_after` + id 游标 + ≤200，排除软删/隐藏，只返回 id/标题/课程/时间）；MCP 只读工具 `sync_questions` 接入白名单与入参校验。后端专项 3 项、Agent 专项 2 项通过。
  - [x] N-06 Agent 作为客户端消费外部 MCP 工具（2026-11-24 完成）：`agent/src/mcp/upstream.ts` 从 `MCP_UPSTREAM_SERVERS` 解析白名单（≤5 服务、每服务 ≤20 工具），低风险工具经工具注册表进入模型工具集，每次调用短连接外部 Server；外部结果不进入授权判断。Agent 专项 6 项通过。
  - [x] N-07 真实 MCP Server 配置管理与高风险工具人工确认（2026-11-24 完成）：新增管理员 `GET /agent/admin/mcp/upstream`（脱敏展示来源/风险/是否模型可见）与 `POST /agent/admin/mcp/upstream/call`；高风险工具须配置 `confirmed: true` 且每次调用经 `POST /internal/agent/approvals` 生成 `call_mcp_tool` 待确认工单，确认前不执行。Agent 专项覆盖建单不执行；真实外部 Server 联调归部署/运维验收，不计入本轮。

## Phase 4: 部署与验收【第三期部署阶段（2026-10-06 用户决策推迟）】

- [ ] 【第三期】T-18 Docker Compose 部署（v2 修订：一期范围 = backend + MySQL；frontend / agent 容器化随第二阶段补充；2026-10-06 v3 修订：整体推迟至第三期部署阶段）
  - 目标：backend + MySQL 容器化；Nginx 统一入口（可选）；不含 Redis（第一阶段）
  - 完成判定：`docker compose up` 一键启动后服务健康检查通过，核心问答主流程可演示
  - 2026-11-26 本地交付：frontend/agent/backend 镜像、五服务生产 Compose、Nginx HTTP/TLS 模板、迁移及备份/恢复脚本已补齐；修正 Agent 的 `BACKEND_BASE_URL` 与前端聚合健康检查地址。当前机器无 Docker、域名、证书、真实模型和云主机，未执行容器启动与生产验收，故不勾完成。

- [x] 【第三期】T-19 测试补齐（2026-11-24 收口）：后端全量 `uv run pytest -q` 863 passed / 29 skipped（跳过项为需真实 MySQL/Docker/外部服务用例，归真实环境验收）；Agent 106 文件 835 passed；前端 82 文件 514 passed；后端 ruff/lint-imports 与前端/Agent tsc/eslint 全绿。认证、权限、问答、互动、通知、治理审批、MCP 白名单与内部接口边界均有专项覆盖。
  - 目标：认证、角色与助教能力位、问答、投票、采纳、通知核心流程 pytest；治理建表与占位接口的边界测试（501 与表结构约束）
  - 完成判定：`uv run pytest` 全部通过且覆盖 E-01~E-13、X-01~X-06 中后端可验证项

- [x] 【第三期】T-20 宪法自检与收尾（2026-11-24 完成）：C-01～C-09 逐条自检记录于 `specs/analyze.md` 2026-11-24 节；C-02/C-03 以三服务全量测试与 lint 为证据，C-04 以源码渐变类检索为证据，C-05/C-06/C-07/C-08/C-09 以架构检索与专项测试为证据。真实浏览器视觉走查、真实 MySQL 迁移与生产部署明确标注归部署验收，不计入本轮。
  - 目标：对照 constitution.md 可适用条款逐条自检——后端 lint 零 error、pytest 全绿、错误消息与接口描述为简体中文、无敏感信息泄漏；C-01 界面文案与 C-04 视觉条款随第二阶段前端实现补检
  - 完成判定：一期自检结果记录到 specs/analyze.md，未适用条款显式标注"待二期"

## 前端补完专项（2026-10-09 用户授权）

后续执行节点修订：用户替换 AGENTS 后要求继续，当前 F-C4 完成验证提交即停下人工审查；未获下一板块批准不连续推进。此前整批审查安排仅保留为历史授权记录。

完整 PR27 已本地合并，前端补完在独立 `feat/frontend-completion` 分支实施，不 push，完成后统一人工审查。范围与方案见 `docs/前端补完计划.md`、plan §5 补充；逐项状态和验证见 `.trae/specs/build-frontend-mvp/tasks.md` 的 F-C1～F-C6。

- [x] F-C 前端正式契约接入与核心页面补完（本地实现验证完成，待人工评审）：用户筛选、本人课程/资格/课程名、用户内容/标签、助教申请审核、问答分页与互动、F-C6 声望余额纠偏、B1 守卫复核、管理端 MCP 审计/外部接入、计划并行设置及 T-22E Skill 管理页已完成；治理沙箱详情改为管理员接口动态加载，不再进入公开前端静态资源。前端 96 文件 615 项、tsc/eslint/rules/build 通过；证据见 `docs/审查记录/前端最终收口/审查记录.md`。真实浏览器验收与人工评审未代替。

本批次补齐 T-18 可本地交付的部署件，但不以单元测试或配置解析替代真实 MySQL、容器启动、生产环境或人工界面验收；T-18 保持未完成，T-19/T-20 整体验收保持原阶段安排。

## Agent 受控运行主干（2026-10-18 用户确认，当前执行入口）

依据 `docs/Agent层设计与实施分期.md`、`docs/Agent层首批实施计划.md` 与 plan 顶部增量方案。本批授权覆盖主干所需的 Agent、后端及 BFF 改动，替代历史“本批不推进 Agent”的执行限制；每块验证提交后仍按 AGENTS.md 等待人工审查，不自动推送部署。

- [x] G-01 可信身份解析：新增 GET /internal/agent/principal，同时校验服务凭证和用户 JWT；初版 70 项回归通过，评审修正后身份专项 19 passed，ruff 和 5 条分层契约通过。用户已审查通过，见 docs/审查记录/G-01可信身份解析/审查记录.md。
- [x] G-02 BFF → Agent → FastAPI 身份链路与工具权限上下文；新增用户检索入口、每请求客户端和工具表、可信只读身份上下文，接通默认任务客户端，修正 course_id 传参与映射。后端 41 项、Agent 62 项、BFF 16 项通过，相关 lint/类型/规则及分层通过。无迁移，已审查通过；证据见 docs/审查记录/G-02用户身份链路/审查记录.md。
- [x] G-03 PlanList、工具白名单和累计执行预算，复用并验证 G-02 已接通的只读检索与默认客户端；Agent 74 项通过，tsc/eslint 通过，无迁移，人工待审查，证据见 docs/Agent层验证记录/G-03.md。
- [x] G-03-C 文档草稿与风险扫描的只读上下文补齐：承接未提交改动，新增正文接口与工具、目标和父级可见性过滤、目标响应匹配与摘录来源标注；后端 72 项、Agent 相关 69 项通过，tsc/eslint/ruff 与 5 条分层契约通过。无迁移，用户已审查通过；见 docs/审查记录/G-03-C只读上下文/审查记录.md。
- [x] G-03-U 统一受控规划入口：聊天及四类生产任务统一接入模型 PlanList，去除固定任务计划与旧聊天工具循环的过渡差异；复用同一运行的白名单与预算，保留各任务来源约束。用户已通过 U2 审查，见 docs/审查记录/G-03-U2统一规划/审查记录.md；不代表 G-04/G-05 已完成。
  - [x] G-03-U1 执行基础：运行拥有累计预算，失败/异常不重置；逐步复核工具策略，401/403 立即停止，引用不读取原型属性。Agent 相关 8 文件 77 passed，tsc/eslint 通过；用户已审查通过，见 docs/审查记录/G-03-U1运行预算/审查记录.md。
  - [x] G-03-U2 聊天与四类任务共用模型规划入口，保留来源、任务目标范围和既有输出契约；相关 11 文件 102 passed，tsc/eslint 通过，用户已审查通过，见 docs/审查记录/G-03-U2统一规划/审查记录.md。
- [x] G-04 运行/计划/工具调用持久化，记录失败停止后续执行，按需增量迁移。用户已通过 B 审查；不代表 G-05/G-06 已完成。
  - [x] G-04-A 后端用户归属与双凭证写入契约：归属迁移、旧服务入口边界、运行状态和 trace 一致性、摘要脱敏；相关 116 passed，ruff 与 5 条分层契约通过，增量迁移隔离验证通过。用户已审查通过；见 docs/审查记录/G-04-A运行归属/审查记录.md。
  - [x] G-04-B 追加式计划/步骤契约、Agent 请求级异步记录器与审计失败阻断，移除生产内存单例；后端相关 88 passed、Agent 相关 119 passed，迁移/ruff/分层/tsc/eslint 通过，用户已审查通过。见 docs/审查记录/G-04-B持久审计/审查记录.md。
- [x] G-05 总结自检、有限返工、超时取消与明确终态。A/B 已审查通过，C 由用户 2026-10-23"继续自验开发"指令通过；真实联调证据归 G-06。
  - [x] G-05-A 模型异常结束校验：聊天流错误/异常结束不得发送 done，结构化输出异常结束不得返回成功或自动修复重试；失败终态审计与错误脱敏。相关 7 文件 93 passed，tsc/eslint 通过，用户已审查通过；见 docs/审查记录/G-05-A模型结束/审查记录.md。
  - [x] G-05-B 整体超时与取消传播、终态清理：模型/工具/后端单次 60 秒、运行累计 180 秒，取消不可降级，独立同凭证失败补写与 SSE 终态投递分别最多 5 秒。Agent 相关 13 文件 150 passed，tsc/eslint 通过，用户已审查通过；见 docs/审查记录/G-05-B超时取消/审查记录.md。
  - [x] G-05-C 来源检查、模型自检与累计有限返工：25 项专项，Agent 全部 17 文件 182 passed，tsc/eslint 通过。结构修复与重规划共用一次返工，工具/时间预算不重置，聊天候选通过检查后发送；验证记录见 docs/Agent层验证记录/G-05-C.md。
- [x] G-06 跨服务集成与批次收口（2026-10-23 实现验证完成，待人工验收）：新增 agent/tests/integration-run.test.ts 10 项，真实 app + 真实 internal-client 经 HTTP 访问本地 mock 后端，覆盖四类任务与聊天成功链路（双凭证、user 路径、蛇形审计事件、trace 透传）及 principal 401/403、工具撤权、审计创建/事件/终态失败错误分支；批次收口 Agent 192 passed + tsc/eslint、后端 439 passed + 20 skipped + ruff + 5 契约、前端 426 passed + eslint 全绿。真实模型联调、真实 MySQL 并发、进程崩溃恢复、三服务部署互通单列为限制；证据见 docs/Agent层验证记录/G-06.md。

## 知识树与教学周报（2026-10-23 用户需求，Q-09 定案，当前执行入口）

对应 spec KN-R01~03、US-21~23、E-14~19、X-07/08 与 plan 顶部增量方案。四项决策：粘贴大纲 AI 建树、差距=未覆盖主题+提问热力、系统每周自动生成、知识树师生可见而周报/教学计划教师私有。K 系列按序推进，每块验证提交后人工审查。

- [x] K-01 后端知识树与教学计划（2026-10-24 实现验证完成）：两张表迁移 k01_knowledge_tree 隔离库三段验证通过；BST 领域规则（sort_key 插入/中序/叶子删除/重复拒绝 E-15/E-16）；树读取登录可见、批量确认写入唯一入口（E-17）、教学计划 CRUD 与越权 403（E-14）；测试 8 项 + 课程回归共 27 passed。
- [x] K-02 后端周报与内部接口（2026-10-24 实现验证完成）：teacher_weekly_reports 迁移 k02_weekly_reports 三段验证、(course_id, week_start) 唯一幂等（E-18 409）；教师私有查询不因管理员旁路（404）；服务级内部接口四组（有树课程清单 E-19/树读取/近期问题软删隐藏排除/周报保存敏感词拦截）与用户级双凭证树读取；K-01 遗留 report_id 存在性校验接通；专项+回归 87 passed。
- [x] K-03 Agent 大纲分析任务（2026-10-24 实现验证完成）：knowledge_tree 任务 + fetchKnowledgeTree 工具（user 路径）+ 程序过滤重复建议（E-17 纯建议不写入）；普通故障降级、401/403 不降级；专项 7 项，Agent 全量 208 passed、tsc/eslint 零 error。
- [x] K-04 Agent 周报调度器（2026-10-24 实现验证完成）：每周定时 + 启动补偿（默认周一 08:00 可配）；服务级无主运行审计、数字全部程序聚合（剔除伪造引用）、409 幂等跳过、单课程失败隔离（X-07）、无树防御跳过（E-19）；专项 9 项，Agent 全量 208 passed。多实例重复触发随 T-18 收敛，单列限制。
- [x] K-05 前端（2026-10-24 实现验证完成）：教师端 teacher/courses/[id]/knowledge 三区块工作台（大纲分析→勾选确认建树、手动拓宽、教学计划、周报差距一键加入/拓宽）；学生端课程详情只读知识树区块；教师课程管理页入口；文案简体中文；新增测试 6 项，前端全量 68 文件 432 passed、eslint 零 error。
- [x] K-06 集成验证与收口（2026-10-24 完成）：三服务全量检查与文档回填（后端 453 passed + 20 skipped + ruff + 5 契约、Agent 208 passed + tsc/eslint、前端 432 passed + eslint；证据见 docs/Agent层验证记录/K-知识树与教学周报.md）。提交阻塞已解除：应 Mimosa 建议将 17 处既有测试 fixture 密码改为运行时随机生成（secrets/crypto.randomUUID，含脱敏测试键名改为黑名单单一事实源）、锚点解析等价重构后全量放行；分六笔提交 2749230～ad9d1c7（密码安全改造/需求方案/后端/Agent/前端/验证回填）。真实模型联调与多实例调度仍单列为限制。

## 执行说明

### PR27 审查修复专项（2026-10-09）

最新用户授权本清单全部完成后统一人工验收，覆盖前述逐块等待节点但不扩大其他实施范围。方案见 plan §6；完成勾选只表示实现验证，不表示人工批准。

- [x] R-01 回答分页、真实总数与跨页锚点定位：72文件411测试、lint零error、rules/build通过；点击主页链接的模拟导航后实际详情渲染第25条回答，另覆盖第401条及过期结果，人工待验收。
- [x] R-02 封禁/解禁独立持久审计、JWT 操作者与同事务回滚；本地测试库迁移到9f27b104c6de，权限、历史、幂等和故障测试通过。启用本地MySQL专项后全量308通过/9跳过，人工待验收。
- [x] R-03 更新用户名搜索、无限期封禁及通知限制文档，删除标签详情过期注释，保留热门内容/限时封禁未完成状态；专项spec/控件/接口说明及上游分析已同步，人工待验收。

1. 严格按 Phase 顺序执行，任务间有依赖不得跳序（T-02a 依赖 T-02；T-05 助教标记依赖 T-02a；T-03 依赖 T-02/T-02a）。
2. 本期实施边界：只做业务后端——T-02a 与 T-03~T-10 的后端部分及 pytest；Phase 3 全部任务与前端页面本期不启动。
3. 每完成一个任务打勾并简述结果；修改 spec/plan/tasks 后必须重跑 `/speckit.analyze` 才能继续 implement。
4. 执行中失败：修复或回改上游文档后重试，不跳过。
5. 第二阶段启动前：重读 spec v3 与 plan v3 的范围标注，重跑 analyze 后再 implement（届时补述前端与 Agent 任务）。

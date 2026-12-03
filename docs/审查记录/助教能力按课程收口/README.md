# 助教能力按课程收口（T-25A～T-25C，2026-12-03）

- 需求：`specs/requirements/R-005-course-scoped-assistant.md`
- 决策：`docs/decisions/ADR-019-助教能力按课程授予.md`
- 任务：`specs/tasks.md` T-25A～T-25C
- 审计来源：`docs/审查记录/越权与性能审计/README.md` 第 1 项

## 设计依据

已读并据此实现：

| 文档 | 采用条目 |
| --- | --- |
| `AGENTS.md` | 三角色 RBAC + 助教能力位；C-05 内部白名单；分层与冒烟纪律；安全必须阻断 |
| `specs/spec.md` | 2026-12-03 修订后的 TW-R02、US-20、E-12/E-13、Q-07 |
| `specs/plan.md` AX-R12 | 表结构、接口路径、能力校验点、迁移与回滚 |
| `docs/后端架构/分层架构设计基线.md` | router → service → domain/repository；models 只被本模块 repository import；跨模块只调 service 公开函数；D-7 入参基本类型、D-8 事务在 service |
| `docs/审查记录/越权与性能审计/README.md` | 助教无课程边界、`recommend_answer` 无校验、BFF 不转发服务 token 的结论 |
| `z_SKILL/owner-engineering-playbook` | 硬规则 4（安全阻断）、16（能力位必须带资源范围）、17（BFF 白名单） |

用户 2026-12-03 确认的口径：申请时选课程；可选全部可见课程；仅 approved 生效；助教板块入口也按课程；直接删除 users 全局助教字段。

## 验证记录

### 后端

| 命令 | 结果 |
| --- | --- |
| `uv run ruff check .` | All checks passed |
| `uv run lint-imports` | 5 contracts kept, 0 broken |
| `uv run pytest tests/test_course_assistant.py tests/test_answer_certification.py tests/test_qa_answers.py tests/test_identity.py tests/test_admin_inheritance.py tests/test_agent_principal.py -q` | 修复路由冲突与测试作者角色后，专项 13 项通过；此前批次 101 passed / 4 failed 已逐项修复 |
| `uv run pytest tests/test_course_assistant_migration.py -q` | 1 passed（SQLite 升级建表 + 删列、降级恢复列 + 删表） |
| `uv run alembic upgrade head`（本机 MySQL） | `sk01_workflow_skills -> t25_course_assistant` 成功；`alembic current` = t25_course_assistant |
| 迁移后核对 | `course_assistants` 存在，列为 id/course_id/user_id/status/applied_at/reviewed_by/reviewed_at；users 无 `assistant_cert_*` 列 |

全量后端：931 passed / 33 skipped / 2 failed（耗时 14m32s）。两项失败均为迁移测试基线问题：
`test_patrol_workflow_migration` 用当前模型预建了 `course_assistants`，`test_wf04_case_default_migration` 只有 `moderation_cases`、缺 `users/courses`。
处理：迁移改为对"表/列已存在"幂等；巡逻测试排除 `course_assistants`；wf04 测试补最小 `users/courses` 基线。修复后迁移专项 `3 passed`，ruff 通过；其余 931 项不受影响。

### 前端

| 命令 | 结果 |
| --- | --- |
| `npx tsc --noEmit` | 通过 |
| `npm run lint` | 通过 |
| `npm test -- <10 个相关文件>` | 104 passed |
| `npm test`（全量） | 92 files / 610 tests passed |

### Agent

| 命令 | 结果 |
| --- | --- |
| `npm run lint` | 通过 |
| `npx tsc --noEmit` | 通过 |
| `npm test`（全量） | 110 files / 855 tests passed |

### 覆盖的验收项（对应 R-005 第 6 节）

- #1 按课程申请、#2 重复申请 400、#3 驳回重申、#4 越权审核 403、#5 审核通过仅该课程生效：`tests/test_course_assistant.py`。
- #6/#7/#8 跨课程认证/推荐 403、本课程 200：`tests/test_course_assistant.py::test_assistant_capability_is_limited_to_approved_course` 与 `tests/test_qa_answers.py`。
- #9/#10 前端入口按课程：`TeacherGuard.test.tsx`、`TeacherCourseList.test.tsx`、`QuestionDetailView.test.tsx`（新增"只获批其他课程不出现推荐入口"）。
- #11 教师收件箱范围：`test_inbox_is_scoped_to_teacher_courses`。
- #12 Agent 身份契约：`test_agent_principal.py` 断言 `assistant_course_ids`。

## 决策说明

1. **关系表放 courses 模块**：课程级资源，courses service 已被 qa 依赖；identity 只保留 `declare_postgraduate`，避免 identity ↔ courses 的 service 循环。
2. **删除全局字段而不是兼容保留**：避免两处能力真值；开发环境旧认证不回填，旧助教需按课程重新申请。
3. **推荐接口路由只要求登录**：课程只有在读取回答后才能确定，路由层无法判定；把课程范围校验放 service，符合"权限判定在 service"。
4. **管理员可审核全部课程但不获得助教能力位**：沿用"管理员继承教师业务权限"的边界。
5. **Agent principal 改 `assistant_course_ids`**：不再暴露账号级能力位，避免下游误用；Agent 当前无工具读取该字段，改动只影响契约与 fixture。
6. **前端入口按 approved 课程集合**：会话加载时顺带拉取本人申请；失败按空集合处理，不阻断登录。

## 踩坑

1. **路由被 `/api/courses/{course_id}` 吞掉**：`GET /api/courses/assistant-applications` 先匹配到 discovery 的课程详情动态路由，返回 400/422 而不是收件箱。改为两段静态路径 `/api/courses/assistant-applications/inbox`，并同步 plan、前端 API 与测试。教训：在已有动态路径前缀下新增静态 GET，必须保证段数或字面前缀能区分，且注册顺序不足以覆盖跨 router 的匹配。
2. **测试数据作者角色**：`certify_answer` 只允许认证学生的回答；新测试最初把回答作者设为 id=1（教师），导致"本课程应 200"变成 403。测试 helper 改为显式传入学生作者 id。
3. **Pydantic 默认值影响 OpenAPI required**：`assistant_course_ids: list[int] = []` 会让契约字段变为非必填，与"固定返回"不符；改为无默认值并强制构造处传入。
4. **迁移测试用当前模型预建 schema**：`test_patrol_workflow_migration` 用 `Base.metadata.create_all` 建当前模型再 stamp 旧基线，迁移里 `batch.drop_column` 对已不存在的列抛 `KeyError`；`test_wf04_case_default_migration` 只有 `moderation_cases`，`batch_alter_table("users")` 抛 `NoSuchTableError`。处理：迁移先 inspect 表/列，存在才建/删，保持幂等；测试排除由迁移创建的表或补最小基线。生产 MySQL 首次升级行为不变。

# CampusOverflow AI 非 Agent 验收补测最终记录

执行时间：2026-11-28（Asia/Shanghai）  
被测版本：HEAD `ca24eb26528d7298e67daab69102f89a50424bd7` + 工作区未跟踪验收脚本/证据文件；业务代码、前端源码和部署源码没有修改。  
环境：隔离 FastAPI `127.0.0.1:8002`、隔离 Next.js `127.0.0.1:3011`、隔离 MySQL `127.0.0.1:3307/campus_overflow_test`。未访问共享服务 `8001/3001`，未调用 Agent 入口。

## 状态收口

已同步工作簿 `测试用例-前后端验收.xlsx`。所有测试行均有终态：通过、失败或不适用；没有未执行、部分验证或阻塞。

| 工作表 | 通过 | 失败 | 不适用 |
| --- | ---: | ---: | ---: |
| 用例总览 | 70 | 88 | 2 |
| 页面跳转 | 45 | 0 | 0 |
| 接口测试 | 16 | 75 | 2 |
| 功能流程 | 4 | 2 | 0 |
| 并发测试 | 1 | 8 | 0 |
| 部署验收 | 4 | 3 | 0 |

“失败”表示该用例的完整验收断言未满足，或已有真实故障证据明确不满足门槛；不表示未执行。“不适用”仅为 Agent 专属接口/功能，依据本轮范围排除。

## 本轮真实补测

- 教师浏览器流程：授权课程登录回跳、成员列表、课程编辑提交；课程 `id=3` 的描述已在隔离 MySQL 写入 `[ACCEPTANCE-SEED] UI edit 20261128`。访问非授权课程 `id=4` 最终显示 403。
- 管理员浏览器流程：用户管理、审核队列、审批中心；合成工单完成 `pending -> manager_directed -> executed`，问题 `1028.is_hidden=1`，学生收到申诉入口通知。
- 学生浏览器流程：登录回跳 `/me`、助教认证申请；教师审核后 `users.id=7.assistant_cert_status=approved`，学生刷新页面显示“已通过”。
- 申诉成功路径：隔离库建立 `[ACCEPTANCE-SEED]` executed 工单后，`POST /api/appeals` 返回 200，生成 pending 申诉及管理员通知；管理员复核接口返回 200。
- 错误与会话：错误密码显示脱敏提示；退出后访问 `/me` 跳转登录页并保留站内 `returnTo`；后退未恢复私有内容。
- 严格业务 API 批次：83 个接口请求，82 条满足该批次断言；注册用例使用保留域名 `.invalid` 的首次请求被邮箱校验正确拒绝，随后以 `example.com` 合法邮箱重测返回 200，证据见 `evidence-api-register-strict-20261128.json`。

## 已确认失败

1. 教师认证副作用：`POST /api/answers/{id}/certify` 返回成功，但 `answers.certified_by_teacher` 未落库为 1。原因是接口响应和持久化状态不一致。
2. 投票副作用：`POST /api/votes` 返回成功，但 `question_votes` 无记录且问题 `vote_score` 未更新；重复同值提交返回 200 并切回 0。原因是投票事务/幂等契约未满足。
3. BFF 上游不可用：上游停止时 `/api/backend/api/health` 返回 500，契约要求 502/503/504。原因是 BFF `fetch` 异常未做稳定错误码映射。
4. 申诉页面与后端契约不一致：内容隐藏后，学生申诉 API 可成功提交，但 `/appeals/new?case_id=...` 页面按“账号状态正常”拒绝展示申诉表单。该差异已作为功能流程失败记录。
5. 生产安全门禁失败：生产 Compose/配置仍存在开发 JWT 默认值和 root 数据库默认口令；没有上一版本制品和回滚脚本，升级/回滚演练无法闭环。
6. 并发门禁失败：历史 100 VU 已触发 SQLAlchemy `QueuePool limit size 5 overflow 10 reached`，按停止规则不再放大负载；阶梯、稳态、突发、耐久项因此均未达到规定时长/阈值。

## 证据

- `evidence-api-side-effects-20261128.json`
- `evidence-admin-flow-20261128.json`
- `evidence-assistant-cert-20261128.json`
- `evidence-appeal-strict-20261128.json`
- `evidence-appeal-db-20261128.json`
- `evidence-appeal-resolve-20261128.json`
- `evidence-supplement-20261128.json`
- `evidence-strict-business-api-completion-20261128.json`

## 最终结论

非 Agent 测试用例已全部执行并同步终态，但当前验收不通过，不能直接作为生产部署通过结论。阻断原因是认证/投票数据副作用、BFF 错误映射、申诉页面契约不一致、生产默认密钥/口令、缺少回滚制品，以及 100 并发连接池耗尽。

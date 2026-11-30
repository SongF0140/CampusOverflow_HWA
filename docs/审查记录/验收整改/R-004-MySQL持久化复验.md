# R-004 认证与投票 MySQL 持久化复验

日期：2026-11-29
环境：本机 MySQL，独立库 `campus_overflow_test`（Alembic 已升级到 head）
目标：回应“接口成功但数据库未落库”的反馈，验证认证、投票、重复请求、并发与分数一致性。

## 1. 认证

文件：`backend/tests/test_qa_certify_mysql.py`

- 认证成功后，用**独立 engine 连接**查询 `answers.certified_by_teacher`，结果为 1。
- 重复认证保持 1（幂等），响应 `certified_by_teacher=true`。
- 取消认证后新连接查询为 0，响应 `false`。
- 每条断言都在 `certify_answer` 内部 `db.commit()` 之后执行，不复用原 Session。

结果：3 passed。

## 2. 投票

文件：`backend/tests/test_interaction_mysql_concurrency.py`

新增 `test_mysql_vote_response_matches_db`，并复用原 9 项并发/切换用例：

- 首次 +1：响应 `(vote_score=1, my_vote=1)`，`question_votes` 1 行，`questions.vote_score=1`。
- 重复同值：按 spec E-04 toggle，响应 `(0,0)`，记录删除，分数归零。
- 改票 -1：响应 `(-1,-1)`，记录值 -1，分数 -1。
- 并发同值投票：两个事务只产生一条有效记录，分数与声誉流水一致。
- 回答投票、采纳竞争、删除竞争沿用原断言。

结果：10 passed（新增 1 + 原 9）。

## 3. 契约结论

- 投票语义为 **toggle**：重复同值=取消，异值=改票；spec E-04、后端 service、前端 `previewVote` 与类型注释一致。
- 认证与投票均在业务事务内更新记录、分数/标记，并在末尾 `commit()`；成功响应返回的是提交后重新读取的值。
- 反馈中“认证 0、投票无记录”与此前证据中“刚创建的问题也查不到”一致，属于验收读连接复用旧事务快照，不是业务未提交。

## 4. 复验命令

```bash
cd campus-overflow-ai/backend
# TEST_MYSQL_DATABASE_URL 指向库名含 test 的已迁移 MySQL 库
uv run pytest tests/test_qa_certify_mysql.py tests/test_interaction_mysql_concurrency.py -q
```

## 5. 边界

- 本次为服务层 + 独立连接验证，未使用验收侧账号与 HTTP 黑盒；验收侧仍需按 READ COMMITTED/新连接复跑一次。
- 已清理本次 UUID 数据，未 drop/truncate 测试库。

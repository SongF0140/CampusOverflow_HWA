# 边缘守卫角色判定收口（模块 6）

> 日期：2026-12-03
> 范围：审计第 6 项「角色判断搬回服务端 layout」

## 设计依据

- `docs/审查记录/越权与性能审计/README.md`：结论「角色来自未验签 JWT」，证据 `frontend/src/features/layout/guard.ts:16-33`、`frontend/src/proxy.ts:20-30`；修复项 6 要求角色判断搬回服务端 layout。
- `docs/decisions/ADR-017-教师域准入与管理员入口调整.md`：`/teacher/**` 仅教师 + 认证研究生助教，管理员 302 `/403`；助教可访问范围由页面级 `TeacherGuard` 细分。
- `AGENTS.md`：三角色 RBAC、助教能力位；前端隐藏只是体验，真实权限由 FastAPI 强制。
- `.trae/rules/coding-style.md` / `conventions.md`：页面默认 Server Components；开发期只跑改动范围冒烟 + 所属服务 lint。
- 现状：浏览器 JWT 存在 HttpOnly Cookie，BFF 转发时注入 `Authorization`；后端 `GET /api/users/me` 返回当前用户。

## 变更

- `frontend/src/features/layout/guard.ts`
  - 删除 `decodeJwtPayload` / `roleFromToken` / `homePathForRole` / 角色分支；
  - `decideGuard` 只判断「受保护路径是否携带登录 Cookie」，不再读取 JWT payload。
- `frontend/src/proxy.ts`
  - 仅补注释与语义对齐：边缘放行后由服务端 layout 判定角色。
- 新增 `frontend/src/shared/utils/access-policy.ts`
  - 管理端：未登录 → login，非 admin → forbidden，admin → allow；
  - 教师域：未登录 → login，admin → forbidden，其余放行（学生范围交 `TeacherGuard`）；
  - `homePathForRole` 供已登录访问登录/注册页时落地。
- 新增 `frontend/src/shared/utils/server-auth.ts`
  - 从 `next/headers` 读取当前端口对应的 `co_token_<port>` Cookie；
  - 服务端调用 `${BACKEND_ORIGIN}/api/users/me` 验签；无 Cookie / 401 / 超时网络错误一律返回 `null`。
- `frontend/src/app/admin/layout.tsx`、`frontend/src/app/teacher/layout.tsx`
  - 改为 async Server Component：`decideXxxAccess(await getServerMe())` 决定 `redirect` 或渲染。
- `frontend/src/app/auth/login/page.tsx`、`frontend/src/app/auth/register/page.tsx`
  - 已登录访问时用验签身份 `redirect(homePathForRole(me.role))`，替代边缘按 JWT 跳转。

## 验证记录

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 守卫 / 策略 / 服务端身份 / layout 测试 | `npm test -- src/features/layout/guard.test.ts src/shared/utils/access-policy.test.ts src/shared/utils/server-auth.test.ts src/proxy.test.ts src/app/admin/layout.test.tsx src/app/teacher/layout.test.tsx` | 35 passed（6 files） |
| 前端 lint | `npm run lint` | 通过 |
| 前端类型检查 | `npx tsc --noEmit` | 通过 |

RED 证据：实现前先跑测试，3 项失败——伪造 `student` Token 访问 `/admin` 仍被边缘判 `403`；带任意 Cookie 访问 `/me` 被判未登录；登录页仍按 JWT 跳首页。`access-policy` / `server-auth` 模块不存在导致 2 个测试文件无法解析。

## 后续（模块 7）：服务端身份短 TTL 缓存

- `server-auth.ts` 对成功身份按 Token 缓存 10s（与后端 `principal_cache_ttl_seconds` 同口径），容量上限 2048、LRU 淘汰；同一 Token 并发未命中复用同一次后端请求；401/超时等失败不写缓存。
- 失效策略：重新登录会换新 Token（新 key）；登出清 Cookie 后旧 key 不可达且随 TTL 淘汰；角色/封禁变更最迟 10s 反映到页面外壳，真实数据请求仍由 FastAPI 逐次鉴权。
- 验证：`npm test -- src/shared/utils/server-auth.test.ts` 9 passed（新增 5 项：缓存命中、不同 Token 隔离、TTL 过期重验、失败不缓存、并发去重）；`npm run lint` / `npx tsc --noEmit` 通过。

### 审查修复

- #1 端口兜底收紧：`pickToken` 改为仅在「同前缀候选恰好 1 个」时兜底，多端并行出现多个候选时按未登录处理，避免 `/auth/login` 按另一端身份跳转。
- #2 登出显式失效：缓存抽到无框架依赖的 `server-me-cache.ts`；新增 `invalidateServerMe(token)`，BFF `api/auth/logout` 按当前 Token 删除单条，不影响同进程其他用户。
- #3 未改：TTL 仍固定 10s，与后端 `principal_cache_ttl_seconds` 同口径；如需环境调优再引入 `SERVER_ME_CACHE_TTL_MS`。
- 验证：`npm test -- server-auth route.test guard access-policy proxy admin/layout teacher/layout` 7 files / 59 passed；`npm run lint` / `npx tsc --noEmit` 通过。

## 决策说明

- 角色判定放在服务端 layout，而不是边缘 `fetch` 后端：layout 在服务端运行时天然可读 HttpOnly Cookie 并复用后端真值，避免给每个静态/公开请求增加边缘往返；边缘只保留「有无 Cookie」的廉价前置判断。
- 服务端验签失败统一按未登录处理（跳登录页），不返回 `403`：过期/损坏 Cookie 与伪造 Cookie 在服务端表现一致，跳登录不会泄露「该账号存在但角色不符」。
- 管理员在教师域仍由服务端直接 `/403`，助教范围继续由 `TeacherGuard` 依据 `assistant_course_ids` 与路径细分——避免 layout 读取无法获得的 pathname。
- 登录/注册页的已登录跳转保留原有 UX，但改用 `/api/users/me` 验签身份，不再信任 Cookie 里的 payload。
- 已闭环（模块 7）：服务端身份查询加入 10s 短 TTL 缓存与并发合并，见上节；其余无遗留。

# 多端并行登录串号：需求、根因与源码修复

> 范围：`campus-overflow-ai/frontend`。对应缺陷：同一浏览器在同一域名的多个端口上并行登录
> 学生 / 教师 / 管理员时，登录态互相覆盖，页面停留在上一个角色。
> 基线：`8689a83`（2026-12-01）。补丁：同目录 `fix.patch`。

## 1. 需求与现象

### 1.1 需求

验收与联调需要**同一浏览器同时持有三个角色**的会话：

| 端 | 地址 | 账号 |
| --- | --- | --- |
| 学生端 | `http://<host>:3000/` | `student1` |
| 教师端 | `http://<host>:3010/teacher` | `teacher1` |
| 管理端 | `http://<host>:3020/admin` | `admin` |

三份实例是**同一份构建产物**，仅 `PORT` 不同。

### 1.2 现象

| # | 现象 | 用户描述 |
| --- | --- | --- |
| S1 | 在 3010 登录教师，落地页仍是“问题广场”（学生首页），顶栏显示 `teacher1` | “还是之前的学生端” |
| S2 | 在 3020 登录管理员，停留在“个人中心” | “页面是不变的” |
| S3 | 已登录学生时打开 3010 的登录页，未看到表单就被弹回 `/` | “默认还是之前的角色” |
| S4 | 一个标签页换账号后，另一个标签页内容不刷新（顶栏变、主体不变） | “页面不变” |

### 1.3 期望

- 三个端口各自独立持有登录态，互不覆盖；
- 登录后按角色落到 `/`、`/teacher`、`/admin`；
- 已登录状态下允许切换账号。

## 2. 根因

三条独立缺陷，S1–S4 是它们叠加的结果。

### R1 会话 Cookie 名是全局常量，没有“来源”维度

```
frontend/src/app/api/backend/[...path]/route.ts:12   const TOKEN_COOKIE = "co_token";
frontend/src/proxy.ts:16                            const TOKEN_COOKIE = "co_token";
frontend/src/app/api/agent/[...path]/route.ts:8     ...startsWith("co_token=")
```

写入时也没有 `Domain`：

```
frontend/src/app/api/backend/[...path]/route.ts:57
return `${TOKEN_COOKIE}=...; Path=/; HttpOnly; SameSite=Lax; Max-Age=${TOKEN_MAX_AGE}${secure}`;
```

按 RFC 6265，Cookie 的作用域只由 **domain + path + secure** 决定，**端口不参与匹配**。
因此 `:3000` 写下的 `co_token`，`:3010`、`:3020` 的请求会原样带上；三份实例读的是同一份登录态，
**最后登录者覆盖前者**。源码的隐含假设是「一个域名只部署一份前端」。

> 三处各自硬编码同一个字符串，也是隐患：任何一处改名都会造成读写不一致。

### R2 守卫把“Cookie 里有角色”当成不可撤销的事实

```
frontend/src/features/layout/guard.ts:94-97
if (AUTH_PAGE_PATHS.has(pathname)) {
  const role = roleFromToken(token);
  return role ? { action: "redirect", destination: homePathForRole(role) } : { action: "allow" };
}
```

只要 Cookie 能解出 role，访问 `/auth/login`、`/auth/register` 一律 302 到该角色首页。
叠加 R1：浏览器里残留学生 JWT 时，教师在 3010 打开登录页会被弹回 `/`，
**根本没有进入登录表单的机会**——这就是 S3，也是 S1 的直接成因（用户以为“登录了没生效”，
实际是“登录动作没有发生”）。

账号切换在源码层面没有出口，唯一自救方式是手动清 Cookie。

### R3 登录态不跨标签同步

```
frontend/src/shared/stores/session-store.ts   loadMe() 只在组件挂载时调用
调用方：TopNav.tsx:35  TeacherGuard.tsx:22  AdminTopbar.tsx:20  MePanel.tsx:24 ...
```

全仓库没有 `storage` 事件或 `BroadcastChannel` 监听。别的标签页改了 Cookie，
已渲染的标签页不会重新拉取，RSC 渲染树保持旧内容 → S4。

> R2、R3 与端口无关，单实例部署下同样存在。

## 3. 方案

### 3.1 选定方案

**会话 Cookie 名加入端口维度**，三处读写口径统一到一个纯函数：

```ts
// frontend/src/shared/utils/token-cookie.ts（新增）
const BASE_NAME = "co_token";
export function tokenCookieName(rawUrl: string): string {
  const url = new URL(rawUrl);
  const port = url.port || (url.protocol === "https:" ? "443" : "80");
  return `${BASE_NAME}_${port}`;      // co_token_3000 / co_token_3010 / co_token_3020
}
```

浏览器允许同一 domain 下并存多个不同名的 Cookie，各端口只读自己那个，逻辑上与三份独立站点等价。

### 3.2 备选与否决理由

| 方案 | 结论 |
| --- | --- |
| 不同子域名 | 未备案域名指向大陆服务器会被运营商拦截（实测 302 到 `webblock.html`），不可用 |
| Cookie `Path` 区分 | Path 只能按路径匹配，无法按端口 |
| 多个 Chrome 隐身窗口 | 隐身窗口共享同一 cookie jar，不隔离（Firefox 才按窗口隔离） |
| 三个不同浏览器 | 可行，但无法在单窗口对照操作，测试成本高 |

### 3.3 影响面

- 单端口部署：仅 Cookie 名由 `co_token` 变为 `co_token_<端口>`，行为不变，升级后需重新登录一次。
- 旧 `co_token` 不再读取，不残留脏状态。
- 后端（FastAPI）无改动，JWT 校验逻辑不变。

## 4. 源码改动

完整 diff 见同目录 `fix.patch`（可直接 `git apply`）。逐项说明：

### 4.1 新增 `frontend/src/shared/utils/token-cookie.ts`

纯函数，无依赖，BFF（Node 运行时）与 `proxy.ts`（Edge 运行时）共用。

### 4.2 `frontend/src/app/api/backend/[...path]/route.ts`

| 位置 | 改动 |
| --- | --- |
| 顶部 | 引入 `tokenCookieName` |
| 原 `TOKEN_COOKIE` 常量 | 删除，改为函数内按请求 URL 计算 |
| `readToken()` | `startsWith(\`${name}=\`)`、`slice(name.length + 1)` |
| `tokenCookie()` / `clearCookie()` | 增加 `name: string` 形参 |
| 4 处调用（登出、损坏 Cookie、登录成功、401 清理） | 传入 `tokenCookieName(request.url)` |

同一文件另含 **R0 变更**（与本缺陷无关，独立提交）：`cookieSecure()`，
见 §6.2。

### 4.3 `frontend/src/app/api/agent/[...path]/route.ts`

`readUserToken()` 按端口名解析 Cookie，去掉硬编码 `"co_token="`。

### 4.4 `frontend/src/proxy.ts`

守卫读取 `request.cookies.get(tokenCookieName(request.url))`，删除本地 `TOKEN_COOKIE` 常量。

## 5. 验证记录

环境：同域三实例 `:3000` / `:3010` / `:3020`，构建后重启。

### 5.1 构建

```bash
npm run build    # 通过；TS 类型检查覆盖本次改动
```

### 5.2 单 cookie jar 三端并行登录（等价真实浏览器）

```
login student1@3000 -> 200  set-cookie: co_token_3000
login teacher1@3010 -> 200  set-cookie: co_token_3010
login admin@3020    -> 200  set-cookie: co_token_3020

jar 内同时存在：co_token_3000 / co_token_3010 / co_token_3020

me@3000 -> student1 / student
me@3010 -> teacher1 / teacher
me@3020 -> admin    / admin
```

三个身份并存，互不覆盖，S1–S3 消除。

### 5.3 页面可达性

```
/          -> 200      /teacher -> 200      /admin -> 200   （三端口各自校验）
```

### 5.4 修复前后对照

| 场景 | 修复前 | 修复后 |
| --- | --- | --- |
| 3010 登录教师 | 被弹回 `/`，显示问题广场 | 进入 `/teacher` 教师工作台 |
| 3020 登录管理员 | 停留个人中心 | 进入 `/admin` |
| 3000 学生会话 | 被教师登录顶掉 | 保持有效 |

### 5.5 代码落地后的自动验证（2026-12-02）

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 前端 lint | `npm run lint` | 通过 |
| 前端全量测试 | `npm test` | 84 文件 / 536 项通过 |
| 前端生产构建 | `npm run build` | 通过 |
| 后端问答回归 | `uv run pytest tests/test_qa_answers.py tests/test_answer_certification.py -q` | 37 passed |
| 后端 lint | `uv run ruff check app/modules/qa/models.py` | 通过 |

新增/更新的回归用例：

- `token-cookie.test.ts`：3000/3010/3020 与缺省 80/443。
- backend BFF / agent BFF / proxy 测试：3010 不读取 3000 的 Cookie。

## 6. 决策说明

### 6.1 只改 R1，未改 R2 / R3

R2（已登录时无法切号）与 R3（跨标签不同步）属于**交互设计变更**，需产品确认，本次不动：

- R2 建议：`/auth/login?switch=1` 作为显式逃生门，带该参数时 `decideGuard` 不弹走；
  或登录页对“角色不匹配”改为提示而非 302。
- R3 建议：`session-store` 订阅 `storage` / `BroadcastChannel`，登录、登出时广播，
  其他标签页 `loadMe()` + `router.refresh()` 重取 RSC。

### 6.2 同批次另有两处独立缺陷（建议单独提交）

| 缺陷 | 位置 | 现象 |
| --- | --- | --- |
| Cookie 在生产构建强制 `Secure`，HTTP 环境下浏览器丢弃 | `route.ts` 的 `cookieSecure()` | 点登录无任何反应 |
| 循环外键未命名 | `backend/app/modules/qa/models.py` | 测试建表 / 迁移降级失败 |

`cookieSecure()` 允许 `COOKIE_SECURE=false` 显式覆盖，仅用于 HTTP 隔离环境，生产仍默认 `Secure`。

### 6.3 遗留限制

- **依赖反向代理透传真实 Host**。若将来前置 Nginx 且未透传 `Host`，`request.url` 的端口会变成
  上游端口，Cookie 名随之改变，用户需重新登录；同一域名下用路径反代多实例时本方案不成立。
- 端口进入 Cookie 名后，`http→https` 迁移（3000 → 443）会造成一次登录态失效，属预期。

## 7. 落地记录

代码已按补丁落地，验证见 §5.5。提交拆分：

| # | Commit message | 文件 |
| --- | --- | --- |
| 1 | `fix: 会话Cookie名按端口区分并兼容HTTP隔离环境` | `token-cookie.ts`(新)、backend BFF、agent BFF、`proxy.ts`、相关测试 |
| 2 | `fix: 循环外键命名保证删表与降级可执行` | `qa/models.py` |
| 3 | `docs: 记录多端登录隔离决策与踩坑` | ADR-015、本记录、`status.md`、skill |

回归范围：登录/登出、401 清理、Agent 转发鉴权、教师端与管理端路由守卫；
单端口部署需额外确认登录态正常。

# Nginx（生产入口）

`default.conf` 挂载到 `/etc/nginx/conf.d/default.conf`，是公网唯一入口。它同时承担前端反代、SSE 转发、入口限流和内部接口隔离。

## 路由

| 路径 | 行为 |
| --- | --- |
| `/` | 反代到 `frontend:3000`，由 Next.js 提供页面 |
| `/api/backend/**` | 经 Next.js BFF 转后端，保留同源 Cookie |
| `/api/agent/**` | 经 Next.js BFF 转 Agent；关闭缓冲和缓存以支持 SSE |
| `/health` | 直接反代后端健康检查，不参与限流 |
| `/internal/**` | 返回 404，禁止公网访问 |

MySQL、backend、agent 和 frontend 端口均不直接暴露公网；backend 仅可绑定本机回环供排障。

## 入口保护

- 每 IP 并发连接上限：1000。
- 每 IP 请求速率：1000 r/s，突发 2000，立即处理不排队。
- 超限统一返回 JSON 429；上游 503 同样输出 JSON。
- 阈值必须与后端 worker 数和数据库连接池预算一起调整，入口上限不能高于后端可承载量。

修改后先执行 `nginx -t`，通过后再 reload 或重建 Nginx 容器。

## TLS

默认 `default.conf` 只监听 HTTP，用于首次部署和健康检查。公网生产必须在 Nginx 或云负载均衡终止 TLS。

同目录提供 `default.ssl.conf.example`。启用 HTTPS 时：

1. 将证书挂载到 `deploy/nginx/certs/fullchain.pem` 与 `privkey.pem`；
2. 用 `default.ssl.conf.example` 替换 Compose 中的 `default.conf` 挂载；
3. 根据实际端口增加 443 映射；
4. 证书和私钥不得提交仓库。

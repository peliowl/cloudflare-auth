# Cloudflare Auth

基于 Cloudflare Workers Python 运行时的认证服务，使用 FastAPI、D1、Google OAuth、Resend 和 Turnstile。浏览器会话通过 `HttpOnly` Cookie 交付，刷新令牌不在前端存储。

## 技术栈

- Cloudflare Workers（Python / FastAPI）
- Cloudflare D1：用户、OAuth、会话、验证码、OAuth state 和一次性交换码
- Google OAuth 2.0 授权码流程
- PBKDF2-SHA256 版本化密码哈希
- HS256 JWT（固定算法、issuer/audience/token type 校验）

## 架构

```text
src/
  main.py            # Worker composition root 与 request context
  app.py             # create_app()、异常处理与来源校验
  auth/              # 登录、注册、OAuth、会话轮换
  users/             # 用户资料、密码、登录历史
  core/              # settings、errors、context、JWT、password
  infrastructure/    # D1 repositories
migrations/          # 唯一 schema source of truth
public/              # 静态前端
tests/               # unit/security/integration-style tests
```

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/healthz` | 健康检查 |
| POST | `/auth/register` | 注册；验证码一次性消费 |
| POST | `/auth/send-verification-code` | 发送验证码；Turnstile + D1 限流 |
| POST | `/auth/login` | 密码登录并设置会话 Cookie |
| POST | `/auth/refresh` | 刷新会话并原子轮换 refresh token |
| POST | `/auth/logout` | 吊销 token family 并清除 Cookie |
| GET | `/auth/oauth/{provider}` | 发起 OAuth |
| GET | `/auth/oauth/callback/{provider}` | 消费 state 并创建一次性 exchange code |
| POST | `/auth/oauth/exchange` | 用 exchange code 建立 HttpOnly 会话 |
| GET/PUT | `/users/me...` | 当前用户资料、地理位置、密码和历史 |

## 本地开发

1. 使用 Node.js 22 或更新版本，然后安装依赖：

   ```bash
   npm install
   ```

2. 配置 secrets：

   ```bash
   cp .dev.vars.example .dev.vars
   ```

3. 应用本地迁移：

   ```bash
   npx wrangler d1 migrations apply DB --local
   ```

4. 启动开发服务器：

   ```bash
   npm run dev
   ```

## 测试与 CI

```bash
python -m compileall -q src
python -m pytest -q
npm run build:css
npx wrangler d1 migrations apply DB --local --persist-to .wrangler/migration-check
```

GitHub Actions 会执行 Python 编译、pytest、npm audit 和空本地 D1 migration。

## 部署

先迁移数据库，再部署 Worker：

```bash
npx wrangler d1 migrations apply DB --remote
npx wrangler deploy
```

`wrangler.jsonc` 需要 D1 binding `DB`。安全状态不再使用 KV，因此不需要 `TOKEN_BLACKLIST`。

可配置参数包括 JWT issuer/audience/TTL、PBKDF2 iterations、OAuth state/exchange TTL、验证码 TTL/冷却/最大尝试次数。所有 secret 只通过 `.dev.vars` 或 `wrangler secret` 提供。

## 安全设计

- Access/refresh JWT 分别强制 `type`，并同时校验 `alg`、`iss`、`aud`。
- Refresh token 只保存 SHA-256 hash；D1 batch 使用 nonce 条件更新并创建下一代 session。
- Refresh token 重用会吊销整个 token family。
- 验证码保存 SHA-256 hash，失败尝试和消费由同一条条件 SQL 原子更新。
- OAuth state 和一次性 exchange code 由 D1 原子消费。
- 未通过 provider 验证的邮箱不能自动绑定或登录已有账号。
- 浏览器只持有 `HttpOnly`、`SameSite=Lax` Cookie，不保存 refresh token。

## 许可证

私有项目，未公开授权。

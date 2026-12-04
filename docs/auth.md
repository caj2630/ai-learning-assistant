# 认证接口（user-auth）

Base URL 默认 `http://localhost:8000`。所有受保护接口依赖 HttpOnly Cookie 会话，前端请求需 `credentials: 'include'`。

会话 Cookie 默认名为 `ala_session`，`HttpOnly`；生产环境设置 `COOKIE_SECURE=true`。

## 密码策略

- 至少 8 位；
- 同时包含字母与数字。

## 注册

```bash
curl -i -c cookies.txt -X POST http://localhost:8000/api/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com","password":"Password123"}'
```

成功返回 `201` 和用户信息，并下发会话 Cookie。邮箱重复返回 `409`。

## 登录

```bash
curl -i -c cookies.txt -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com","password":"Password123"}'
```

凭证错误返回 `401`，且不区分"邮箱不存在"与"密码错误"。

## 当前用户

```bash
curl -b cookies.txt http://localhost:8000/api/auth/me
```

## 登出

```bash
curl -b cookies.txt -X POST http://localhost:8000/api/auth/logout
```

会话在服务端被撤销，后续请求返回 `401`。

## 找回密码

```bash
curl -X POST http://localhost:8000/api/auth/password/forgot \
  -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com"}'
```

无论邮箱是否存在都返回相同结果。开发环境（`EMAIL_PROVIDER=console`）会在后端日志中打印重置链接。

## 重置密码

```bash
curl -X POST http://localhost:8000/api/auth/password/reset \
  -H 'Content-Type: application/json' \
  -d '{"token":"<邮件中的令牌>","new_password":"Newpass123"}'
```

令牌一次性使用且有过期时间；重置成功后该用户所有既有会话被撤销。

## 限流

认证接口受 `RATE_LIMIT_AUTH`（默认 `10/minute`）限制，超限返回 `429`。

## 跨站与 CORS

- 开发：前端 `http://localhost:5173` 与后端 `http://localhost:8000` 同站（不同端口），`SameSite=Lax` 可用。
- 生产：建议前后端使用同一注册域的子域（如 `app.example.com` 与 `api.example.com`）。若确需跨站，设置 `COOKIE_SAMESITE=none`、`COOKIE_SECURE=true`，并将 `CORS_ORIGINS` 设为前端精确来源。

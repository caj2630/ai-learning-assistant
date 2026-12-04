# 部署方案（海外托管）

目标拓扑：

```
浏览器
  |
  v
Vercel 静态托管 (app.example.com)   ← React 构建产物
  |  /api (HTTPS, 携带 Cookie)
  v
小 VM (api.example.com)             ← FastAPI + SQLite
  +-- Caddy: 自动 HTTPS / 反向代理
  +-- Docker Compose: app 容器 + caddy 容器
  +-- SQLite 数据卷 (/data/app.db)
  +-- 每日备份 (scripts/backup_db.py → 对象存储)
  |
  +--> 国内 LLM API (DeepSeek/Qwen)
  +--> Resend / Brevo (邮件)
```

> 面向中国大陆用户时，Vercel/GitHub Pages 访问可能偏慢或不稳。若体验不达标，后续迁国内云 + ICP 备案（架构不变）。

## 1. 后端部署到小 VM

前提：一台海外小 VM（或 GCP e2-micro 免费层），已安装 Docker 与 Docker Compose，域名 `api.example.com` 的 A 记录指向该 VM。

```bash
git clone <repo> && cd ai-learning-assistant

cp backend/.env.example backend/.env
# 编辑 backend/.env：
#   DATABASE_URL=sqlite:////data/app.db
#   SECRET_KEY=<足够长的随机串>
#   FRONTEND_BASE_URL=https://app.example.com
#   CORS_ORIGINS=https://app.example.com
#   COOKIE_SECURE=true
#   COOKIE_SAMESITE=lax
#   LLM_BASE_URL / LLM_API_KEY / LLM_PLAN_MODEL / LLM_RECO_MODEL
#   EMAIL_PROVIDER=resend / RESEND_API_KEY / EMAIL_FROM
#   ENABLE_SCHEDULER=true   # 开启每日推荐预生成
#   NIGHTLY_AT_UTC=16:10    # 16:10 UTC = 北京 00:10
#   SENTRY_DSN=（可选）

DOMAIN=api.example.com docker compose up -d --build
```

Caddy 会自动申请证书。检查：

```bash
curl https://api.example.com/health   # {"status":"ok"}
```

### 夜间推荐预生成

`ENABLE_SCHEDULER=true` 时，应用进程内每天 `NIGHTLY_AT_UTC`（默认 16:10 UTC）为有考试的用户预生成次日推荐；LLM 失败会降级为规则排程（见 `docs/ai.md`）。

若不想在应用进程内调度，保持 `ENABLE_SCHEDULER=false`，改用宿主机 cron：

```cron
10 16 * * * cd /opt/ai-learning-assistant && docker compose exec -T app python -m app.jobs.nightly >> /var/log/ala-nightly.log 2>&1
```

## 2. 数据库备份

`docker-compose.yml` 已把仓库的 `scripts/` 只读挂载到容器 `/app/scripts`，并把 `./backups` 挂到 `/backups`，所以备份在容器内执行、文件直接落到宿主机 `./backups`：

```bash
cd /opt/ai-learning-assistant
docker compose exec -T app python /app/scripts/backup_db.py
```

- 用 `sqlite3` 的在线 backup API，可在服务运行时安全备份。
- 默认保留 7 天（`KEEP_DAYS`），可用环境变量覆盖。
- 备份文件形如 `./backups/app-YYYYmmdd-HHMMSS.db`。

cron（每天 03:00 备份，03:30 上传对象存储）：

```cron
0 3 * * * cd /opt/ai-learning-assistant && docker compose exec -T app python /app/scripts/backup_db.py >> /var/log/ala-backup.log 2>&1
30 3 * * * rclone copy /opt/ai-learning-assistant/backups r2:ala-backups >> /var/log/ala-backup.log 2>&1
```

- 先在本机用 `rclone config` 配好远端（R2/B2）。
- 也可以在备份脚本中设置 `RCLONE_REMOTE` 让容器内直接上传（需在镜像内安装 rclone，当前镜像未装）。

**恢复演练**（验证备份可用）：

```bash
# 取一份备份到本地
rclone copy r2:ala-backups/app-YYYYmmdd-HHMMSS.db ./restore-test.db
python - <<'PY'
import sqlite3
con = sqlite3.connect('restore-test.db')
print(sorted(r[0] for r in con.execute("select name from sqlite_master where type='table'")))
PY
```

恢复时停服，将备份复制回 `/data/app.db`，再启动容器。

> SQLite 为单文件单实例：备份前无需停服，但恢复时会丢失备份时间点之后的数据，属预期。

## 3. 前端发布到 Vercel

1. 在 Vercel 导入仓库，Root Directory 选择 `frontend`。
2. Build Command `npm run build`，Output Directory `dist`。
3. 环境变量 `VITE_API_BASE_URL=https://api.example.com`。
4. 绑定自定义域名 `app.example.com`。
5. `frontend/vercel.json` 已配置 SPA 回退到 `index.html`。

## 4. Cookie / CORS 约定

- **推荐**：前端 `app.example.com`、后端 `api.example.com` 同属一个注册域 → 同站，`COOKIE_SAMESITE=lax` 即可，`CORS_ORIGINS=https://app.example.com`。
- 若前后端分属不同注册域（如 `*.vercel.app` 与 `*.fly.dev`）：设 `COOKIE_SAMESITE=none`、`COOKIE_SECURE=true`，并把 `CORS_ORIGINS` 设为前端精确来源。避免使用通配来源搭配 credentials。

## 5. 邮件（Resend / Brevo）

1. 在服务商添加发信域名，按其提示配置 DNS：**SPF、DKIM、DMARC**。
2. 设置 `EMAIL_PROVIDER=resend`、`RESEND_API_KEY`、`EMAIL_FROM`（使用已验证域名）。
3. 开发环境可保持 `EMAIL_PROVIDER=console`，重置链接只打印在后端日志。
4. 验证：调用 `/api/auth/password/forgot` 后检查收件箱；国内邮箱注意检查垃圾箱。

## 6. 可观测性与告警

- `SENTRY_DSN` 已接入（`sentry-sdk`，仅设置时启用），用于后端异常。
- 用免费 UptimeRobot 每 5 分钟探测 `https://api.example.com/health`。
- 在 DeepSeek/Qwen 控制台设置用量/预算告警；在 Vercel / VM 提供商开启额度告警。

## 7. 回滚

- 前端：Vercel 一键回退到上一个部署。
- 后端：`git checkout <previous-tag> && docker compose up -d --build`；数据库恢复最新备份。

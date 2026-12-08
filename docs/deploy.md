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

## 0. GCP e2-micro 开通（免费层）

1. 创建 GCP 项目并启用结算（免费层也需绑定信用卡）。
2. Compute Engine → 创建实例：
   - 名称 `ala-api`，区域 `us-west1`（免费层区域），机器类型 `e2-micro`
   - 启动磁盘 Debian 12，30 GB 标准持久磁盘
   - 防火墙勾选「允许 HTTP 流量」「允许 HTTPS 流量」
3. 记下外部 IP，用浏览器 SSH 或 `gcloud compute ssh` 登录。
4. 在 VM 上执行引导脚本：

```bash
sudo apt-get install -y git
sudo git clone https://github.com/caj2630/ai-learning-assistant.git /opt/ai-learning-assistant
sudo chown -R "$USER": /opt/ai-learning-assistant
cd /opt/ai-learning-assistant
bash deploy/vm_bootstrap.sh   # 安装 Docker、1GB swap、防火墙、rclone
```

5. 重新登录（或 `newgrp docker`）后继续第 1 节。

> 免费层仅美区，大陆访问延迟约 150–250 ms；且每月 1 GB 免费出站流量**不含中国大陆**，面向大陆用户会产生少量流量费，建议开启预算告警。

**域名二选一：**

- **推荐**：自己的域名，`api.example.com` A 记录指向 VM 外部 IP；前端用 `app.example.com`（Vercel 绑定），同注册域，Cookie 最稳。
- **只用默认域名**：后端用 `sslip.io`，把 IP 的点换成连字符，如 `34-82-11-22.sslip.io`，无需配置 DNS，Caddy 仍能自动签发证书。此时前后端跨站，必须设 `COOKIE_SAMESITE=none`、`COOKIE_SECURE=true`；注意 Safari/Firefox 可能拦截第三方 Cookie 导致登录态失效，长期仍建议改用子域。

## 1. 后端部署到小 VM

前提：一台海外小 VM（或 GCP e2-micro 免费层），已安装 Docker 与 Docker Compose，域名 `api.example.com` 的 A 记录指向该 VM。

```bash
git clone <repo> && cd ai-learning-assistant

cp backend/.env.example backend/.env
# 编辑 backend/.env（默认域名路径的完整示例见 deploy/production.env.example）：
#   DATABASE_URL=sqlite:////data/app.db
#   SECRET_KEY=<足够长的随机串>
#   FRONTEND_BASE_URL=https://app.example.com
#   CORS_ORIGINS=https://app.example.com
#   COOKIE_SECURE=true
#   COOKIE_SAMESITE=lax          # 用 sslip.io 等跨站默认域名时改为 none
#   LLM_BASE_URL / LLM_API_KEY / LLM_PLAN_MODEL / LLM_RECO_MODEL
#   EMAIL_PROVIDER=resend / RESEND_API_KEY / EMAIL_FROM
#   或 EMAIL_PROVIDER=brevo / BREVO_API_KEY / EMAIL_FROM
#   ENABLE_SCHEDULER=true   # 开启每日推荐预生成
#   NIGHTLY_AT_UTC=16:10    # 16:10 UTC = 北京 00:10
#   LOG_LEVEL=INFO
#   SENTRY_DSN=（可选）

DOMAIN=api.example.com docker compose up -d --build
```

Caddy 会自动申请证书。检查：

```bash
curl https://api.example.com/health   # {"status":"ok","db":"ok"}
```

`/health` 同时探测数据库：数据库不可用时返回 `503` 与 `{"status":"degraded","db":"error"}`，Docker 健康检查与外部探活都会判为不健康。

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
- 备份完成会自动执行 `PRAGMA integrity_check`，校验失败会删除损坏文件并以非零码退出。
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
rclone copy r2:ala-backups/app-YYYYmmdd-HHMMSS.db ./app-restore-test.db

# 校验并恢复到临时库，不碰生产库
DB_PATH=./restore-check.db python scripts/restore_db.py ./app-restore-test.db
```

`scripts/restore_db.py` 会先执行 `PRAGMA integrity_check`，再写入目标库；目标已存在时必须加 `--force`，此时原库及 `-wal`/`-shm` 会被移到 `<db>.pre-restore-<时间戳>` 以便回退。

正式恢复时停服，将备份复制回数据卷（或对容器内 `/data/app.db` 执行上面的恢复命令），再启动容器：

```bash
docker compose stop app
docker compose run --rm --no-deps app python /app/scripts/restore_db.py /backups/app-YYYYmmdd-HHMMSS.db --force
docker compose start app
```

> SQLite 为单文件单实例：备份前无需停服，但恢复时会丢失备份时间点之后的数据，属预期。

## 3. 前端发布到 Vercel

1. 在 Vercel 导入仓库，Root Directory 选择 `frontend`。
2. Build Command `npm run build`，Output Directory `dist`。
3. 环境变量 `VITE_API_BASE_URL=https://api.example.com`（默认域名路径下为 `https://<VM-IP-连字符>.sslip.io`）。
4. 绑定自定义域名 `app.example.com`（使用默认域名时跳过，直接用 `*.vercel.app`）。
5. `frontend/vercel.json` 已配置 SPA 回退到 `index.html`。

> 当前项目已链接到 Vercel（项目名 `ai-learning-assistant`），且 Root Directory 已设为 `frontend`、Output Directory 为 `dist`。若 CLI 上传受网络限制，提交并推送到 `main` 即可触发 Vercel 自动构建。

## 4. Cookie / CORS 约定

- **推荐**：前端 `app.example.com`、后端 `api.example.com` 同属一个注册域 → 同站，`COOKIE_SAMESITE=lax` 即可，`CORS_ORIGINS=https://app.example.com`。
- 若前后端分属不同注册域（如 `*.vercel.app` 与 `*.fly.dev`）：设 `COOKIE_SAMESITE=none`、`COOKIE_SECURE=true`，并把 `CORS_ORIGINS` 设为前端精确来源。避免使用通配来源搭配 credentials。

## 5. 邮件（Resend / Brevo）

1. 在服务商添加发信域名，按其提示配置 DNS：**SPF、DKIM、DMARC**。
2. Resend：设置 `EMAIL_PROVIDER=resend`、`RESEND_API_KEY`、`EMAIL_FROM`（使用已验证域名）。
3. Brevo：设置 `EMAIL_PROVIDER=brevo`、`BREVO_API_KEY`、`EMAIL_FROM`。
4. 开发环境可保持 `EMAIL_PROVIDER=console`，重置链接只打印在后端日志。若选择了 `resend`/`brevo` 却未填对应 API Key，会自动回退到 console 并打印警告。
5. 验证：调用 `/api/auth/password/forgot` 后检查收件箱；国内邮箱注意检查垃圾箱。

## 6. 可观测性与告警

- `SENTRY_DSN` 已接入（`sentry-sdk`，仅设置时启用），用于后端异常。
- `LOG_LEVEL` 控制后端日志级别（默认 `INFO`）；生产建议保持 `INFO`，排查时临时调为 `DEBUG`。
- `/health` 会同时检查数据库连通性，返回 `{"status":"ok","db":"ok"}`；数据库异常时返回 `503`。
- 用免费 UptimeRobot 每 5 分钟探测 `https://api.example.com/health`。
- 在 DeepSeek/Qwen 控制台设置用量/预算告警；在 Vercel / VM 提供商开启额度告警。

## 7. 回滚

- 前端：Vercel 一键回退到上一个部署。
- 后端：`git checkout <previous-tag> && docker compose up -d --build`；数据库用 `scripts/restore_db.py` 恢复最新备份。

## 8. 上线验收清单

对应 `openspec/changes/add-ai-learning-assistant/tasks.md` 中剩余的四项：

- **7.2 部署与备份**
  - [ ] VM 上 `docker compose up -d --build` 成功，数据卷 `/data` 持久化
  - [ ] `curl https://api.example.com/health` 返回 `{"status":"ok","db":"ok"}`
  - [ ] 手动执行 `backup_db.py` 生成备份，`rclone` 上传对象存储成功
  - [ ] 用 `restore_db.py` 从对象存储取回的备份恢复到临时库，数据完整
- **7.3 前端与生产登录态**
  - [ ] Vercel 构建成功，`VITE_API_BASE_URL` 指向后端
  - [ ] 自定义域名可访问，刷新任意路由不回 404
  - [ ] 生产环境注册→登录→刷新页面仍保持登录（`COOKIE_SAMESITE`/`CORS_ORIGINS` 正确）
- **7.4 邮件**
  - [ ] 发信域名 SPF/DKIM/DMARC 校验通过
  - [ ] `/api/auth/password/forgot` 触发的邮件可送达（含国内邮箱垃圾箱检查）
  - [ ] 重置链接可用，用后失效且旧会话被撤销
- **7.6 可观测性**
  - [ ] 设置 `SENTRY_DSN` 后故意触发一个未捕获异常，Sentry 可见
  - [ ] UptimeRobot 探测 `/health`，数据库故障时能收到告警
  - [ ] LLM 与托管平台的用量/预算告警已开启

# Design

## Context

全新项目（greenfield），无既有代码与历史包袱。需求动机见 `proposal.md - Why`，能力契约见 `specs/*/spec.md`。约束来自与用户的决策：技术栈为 React + TypeScript + Tailwind（前端）、FastAPI + SQLite（后端）；目标规模几百到几千用户；托管预算尽量免费；认证方式为邮箱 + 密码；AI 使用国内模型（DeepSeek/Qwen）；部署倾向 Vercel / GitHub Pages + 海外小 VM、不备案。

## Goals / Non-Goals

**Goals:**

- 用最简单的架构（单机 FastAPI + SQLite）跑通「拆计划 → 每日推荐 → 打卡 → 统计」闭环。
- 认证安全、多用户数据严格隔离。
- AI 仅用于生成计划结构与推荐文案，核心排程逻辑确定、可控、可降级。
- 以接近零的托管成本支撑几百到几千用户的读多写少负载。
- 保持技术路径平滑：未来可迁 Postgres、可换 LLM 供应商而不改业务代码。

**Non-Goals（设计层面）:**

- 不做分布式、多副本、水平扩展的架构（MVP 单机）。
- 不内置题库、不做做题判分、不做内容生成。
- 不做离线优先、移动原生 App、第三方登录。
- 不解决大陆网络合规（备案）问题——按海外托管设计。

## Decisions

### D1. 单机 FastAPI + SQLite（而非 Serverless / BaaS）

- **选择**：一台小 VM 上运行 FastAPI，SQLite 存于持久卷并开启 WAL。
- **理由**：贴合开发者既有栈；无冷启动；SQLite 原生、无远程数据库适配成本；备考场景每人每天仅几次写操作，单机 WAL 足以支撑几百到几千读多写少用户。
- **备选**：① Cloud Run + Turso（免费但冷启动 + libSQL 适配）；② Supabase BaaS（省运维但偏离 FastAPI 主导）。二者均增加组件与调试面，MVP 不选。

### D2. 前端 React + TS + Vite + Tailwind，静态托管

- **选择**：Vite 构建静态产物，部署 Vercel（备选 GitHub Pages）；SPA 路由由托管方回退到 `index.html`。
- **理由**：免费 CDN、部署简单、与栈一致。Vercel 优于 GitHub Pages 之处：内置 SPA 回退与预览部署。

### D3. 数据访问加 Repository 层，SQLite 可平滑迁移 Postgres

- **选择**：业务逻辑不直接拼 SQL，统一经 Repository 接口；SQLite 使用 WAL 模式，单写入者模型。
- **理由**：规模增长或并发上升时，仅替换 Repository 实现即可迁 Postgres；避免早期耦合。

### D4. 认证采用「服务端会话 + HttpOnly Cookie」，而非纯 JWT

- **选择**：登录后签发不透明会话令牌，令牌哈希入库（`sessions` 表），通过 `HttpOnly; Secure; SameSite` Cookie 下发；密码用 Argon2 哈希；密码重置使用一次性、带有效期的令牌，重置后撤销全部既有会话。
- **理由**：服务端会话可即时撤销（登出、改密），更适合"登出即失效"和小规模产品；JWT 无状态但撤销需额外黑名单，MVP 复杂度更高。
- **跨站注意**：前端（Vercel 域名）与后端（VM 域名）分属不同站点时，Cookie 需 `SameSite=None; Secure`，后端须精确配置 CORS 允许来源并携带凭证；推荐为前后端配置同一注册域的子域（如 `app.example.com` 与 `api.example.com`）以降低跨站复杂度。

### D5. AI 走「OpenAI 兼容接口 + LLM 适配层」，分层模型 + 夜间预生成

- **选择**：抽象统一接口 `generate_plan(input) -> PlanDraft` 与 `generate_recommendation(context) -> RecommendationDraft`；底层调用 DeepSeek/Qwen 的 OpenAI 兼容接口，`base_url`、模型名走配置。计划拆解用旗舰/推理款，每日文案用轻量款。每日推荐在夜间批处理任务中为活跃用户预生成并落库，而非每次请求实时调用。
- **理由**：适配层隔离供应商差异，便于切换与压价；分层+批处理把高频调用成本压到最低；落库缓存避免重复调用。
- **结构化与校验**：要求模型输出 JSON，用 Pydantic 校验；失败重试一次，仍失败则降级到规则排程（见 D6）。

### D6. 推荐核心是确定性规则，LLM 只负责"解释"

- **选择**：规则/掌握度模型计算任务优先级——到期未完成、掌握度低、所处阶段（基础/强化/冲刺）权重、剩余天数等；LLM 仅为已选出的任务生成理由文案。
- **理由**：保证推荐结果稳定、可测试、可解释、可降级；避免把排程正确性交给不可控的生成模型。

### D7. 部署：Vercel 前端 + 海外小 VM 后端 + Caddy + 对象存储备份

- **选择**：前端 Vercel 静态托管；后端部署于 Fly.io（约 $2–3/月）或 GCP e2-micro 免费层；Caddy 提供自动 TLS 与反向代理；SQLite 每日 `.backup` 上传对象存储（R2/B2）。海外托管、不备案。
- **理由**：成本最低且与 D1 一致。
- **已知代价**：大陆访问 `.vercel.app` / `.github.io` 常慢或间歇不可用；若用户主要在大陆，后续需评估迁国内云 + 备案（见 Risks）。

### D8. 邮件：Resend/Brevo 免费额度 + 可降级的验证

- **选择**：密码重置与（可选）邮箱验证经 Resend/Brevo 发送，配置 SPF/DKIM/DMARC。MVP 允许"注册即用"，邮箱主要承担找回密码；邮箱验证可作为后续增强，不阻塞注册。
- **理由**：降低对国内邮件送达率的依赖。

## 数据模型（核心表）

| 表 | 关键字段 | 说明 |
|----|---------|------|
| `users` | id, email(唯一), password_hash, timezone, created_at | 账号 |
| `sessions` | id, user_id, token_hash, expires_at, revoked_at | 服务端会话，可撤销 |
| `password_reset_tokens` | id, user_id, token_hash, expires_at, used_at | 一次性重置 |
| `exams` | id, user_id, name, exam_date, daily_minutes | 考试 |
| `subjects` | id, exam_id, name, position | 科目 |
| `chapters` | id, subject_id, name, position | 章节/知识点 |
| `plan_tasks` | id, exam_id, subject_id, chapter_id, phase, scheduled_date, title, est_minutes, status, position | 分阶段计划任务 |
| `study_logs` | id, user_id, task_id, log_date, completed, duration_minutes, mastery, note, completed_at | 打卡与记录 |
| `recommendations` | id, user_id, for_date, payload(JSON), status, created_at | 每日推荐缓存 |

所有查询以 `user_id` 为隔离边界；`exams/subjects/chapters/plan_tasks` 通过归属链追溯到用户。

## API 概览（REST，`/api`）

- 认证：`POST /auth/register`、`/auth/login`、`/auth/logout`、`/auth/password/forgot`、`/auth/password/reset`
- 计划：`/exams`（CRUD）、`/exams/{id}/subjects`、`/subjects/{id}/chapters`、`/exams/{id}/plan`（查看/编辑/重排）、`POST /exams/{id}/plan/generate`（AI 拆解）
- 记录：`POST /logs`（打卡/时长/掌握度/备注）、`GET /logs?from&to`
- 推荐：`GET /recommendations/today`、`POST /recommendations/{id}/adopt`、`/skip`
- 统计：`GET /dashboard/summary`

## Risks / Trade-offs

- **大陆访问**：Vercel/GitHub Pages 在国内慢或不稳 → 先上线验证；若用户主要在大陆，规划迁国内云 + 备案，或为前端接入国内可用 CDN。
- **SQLite 单点与并发**：单文件、单机 → WAL + 单写入者 + 每日备份；达到写并发瓶颈时经 Repository 迁 Postgres。
- **跨站 Cookie/CORS**：前后端分域时登录态易失效 → 优先同注册域子域部署；否则严格配置 `SameSite=None; Secure` 与 CORS 白名单。
- **邮件送达**：国内邮箱对海外发信易判垃圾 → SPF/DKIM/DMARC；注册不强制验证，找回密码提供重试与客服兜底。
- **LLM 输出质量与成本**：JSON 结构校验 + 可编辑 + 规则降级；每日文案用轻量模型并夜间批处理缓存。
- **免费层休眠/额度**：免费 VM 可能休眠或超限 → 选常驻小实例或加存活探活；监控额度。

## Migration Plan

- 这是首个版本，无数据迁移。
- **部署顺序**：① 准备 VM 与持久卷、域名与 TLS；② 部署 FastAPI + SQLite + 夜间任务；③ 构建并发布前端到 Vercel；④ 配置邮件、LLM 密钥与环境变量；⑤ 冒烟测试认证、计划生成、打卡、推荐、Dashboard。
- **回滚**：前端回退上次 Vercel 部署；后端保留上一版镜像/tag，数据库每次迁移前先备份，回滚时恢复备份。

## Open Questions

- DeepSeek/Qwen 的具体模型名与当期定价，在实现时按官方文档确认（不影响架构与任务拆分）。
- 邮件服务最终选 Resend 还是 Brevo，可在实现时按送达表现决定。
- 是否在 MVP 加入邮箱验证，作为可选增强，不改变规格与方案。

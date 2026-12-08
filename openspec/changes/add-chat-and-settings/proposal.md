# Proposal

## Why

侧边栏的「AI 对话」「设置」长期是禁用占位，Dashboard 上的对话卡与学习提醒卡也是静态假内容：考生已经有计划、打卡、推荐和统计数据，却没法追问「我到底该先学哪一科」，也没有任何入口能改时区、改密码或退出其他设备。把已有数据接给一个对话入口、并补齐账号自助能力，成本低且让闭环更完整。

## What Changes

- **AI 对话**：新增多轮对话能力。助手每次回答都基于该考生的考试、统计、科目进度、今日与逾期任务、低掌握度任务作答；模型不可用时降级为基于数据的规则回复并明确标注，不阻塞使用。支持查看历史、清空对话、发送限流。
- **设置**：新增账号设置能力。包含账号信息与时区、每日学习提醒（开关与时间，按用户时区发送邮件，每天最多一封且只在当天有未完成任务时发送）、修改密码、退出所有设备、删除账号。
- **导航**：侧边栏与窄屏导航的「AI 对话」「设置」由禁用占位改为可跳转路由（`/chat`、`/settings`）。
- **Dashboard**：AI 对话与学习提醒两张卡片由静态占位改为真实入口与真实设置状态。
- 明确不做：语音/图片输入、对话内直接修改计划或打卡数据、站内推送提醒（仅邮件）、数据导出。

## Capabilities

### New Capabilities

- `ai-chat`: 基于考生学习数据的多轮问答、上下文可解释性、模型不可用时的降级与对话记录管理。
- `account-settings`: 账号信息与时区、密码修改、会话管理、账号注销，以及每日学习提醒的偏好与投递。

### Modified Capabilities

- `app-shell`: 导航项由四个增加到六个，「AI 对话」「设置」不再是禁用占位。
- `dashboard-layout`: 「AI 对话」与「学习提醒」区块不再是静态占位卡片。

## Impact

- **后端**：新增 `chat_messages`、`user_settings` 两张表与 `routers/chat.py`、`routers/settings.py`、`services/chat.py`、`jobs/reminders.py`；`auth` 增加修改密码、退出所有设备、删除账号三个接口；`llm` 适配层增加自由文本多轮调用；新增配置项 `LLM_CHAT_MODEL`、`CHAT_HISTORY_LIMIT`、`CHAT_MESSAGE_CAP`、`RATE_LIMIT_CHAT`、`REMINDER_POLL_SECONDS`。
- **前端**：新增 `/chat`、`/settings` 两个页面与 `ChatEntryCard`、`RemindersCard` 两个看板卡片，移除两个占位组件。
- **依赖**：无新增第三方依赖（复用现有 httpx / SQLAlchemy / 邮件通道）。
- **数据**：项目使用 `create_all()` 建表，仅新增表、不改动既有表结构，既有数据库可直接升级。

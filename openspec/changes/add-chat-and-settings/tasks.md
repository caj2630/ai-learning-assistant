# Tasks

## 1. 数据模型与配置

- [x] 1.1 新增 `chat_messages` 与 `user_settings` 两张表（不改既有表结构），验证服务启动后 `create_all()` 建表成功且既有库可直接升级
- [x] 1.2 新增配置项 `LLM_CHAT_MODEL`、`CHAT_HISTORY_LIMIT`、`CHAT_MESSAGE_CAP`、`RATE_LIMIT_CHAT`、`REMINDER_POLL_SECONDS` 并同步 `.env.example`，验证缺省值下服务可启动

## 2. AI 对话（ai-chat）

- [x] 2.1 LLM 适配层支持自由文本多轮调用（与 JSON 模式共存），验证 mock 客户端可跑通一次对话调用
- [x] 2.2 实现上下文快照（考试、统计、科目进度、今日/逾期任务、低掌握度任务），验证 `GET /api/chat/context` 返回当前用户数据
- [x] 2.3 实现 `GET/POST/DELETE /api/chat/messages` 与历史回放、存储裁剪、发送限流，验证历史正序、清空后为空、超限被拒
- [x] 2.4 实现模型不可用时的规则降级并标记 `generated_by`，验证无密钥时仍返回基于数据的回复
- [x] 2.5 编写 `backend/tests/test_chat.py`（含跨用户隔离），验证后端测试全过
- [x] 2.6 前端实现 `/chat` 页面（气泡、快捷提问、清空、`?q=` 自动发送、降级标注），验证 build 与 lint 无新增警告
- [x] 2.7 编写 `docs/chat.md`，验证其中接口示例与实现一致

## 3. 账号设置（account-settings）

- [x] 3.1 实现 `GET/PUT /api/settings`（时区校验、提醒时间规范化），验证非法时区返回 400、非法时间返回 422
- [x] 3.2 实现修改密码、退出所有设备、删除账号三个接口，验证当前会话保留/失效与删号级联清理
- [x] 3.3 实现提醒投递任务（按用户时区、每天最多一封、仅当天有未完成任务时发送）并接入调度循环，验证未到点不发送、同日不重复发送
- [x] 3.4 编写 `backend/tests/test_settings.py`，验证后端测试全过
- [x] 3.5 前端实现 `/settings` 页面（账号信息、提醒、修改密码、登录设备、删除账号二次确认），验证 build 与 lint 无新增警告
- [x] 3.6 编写 `docs/settings.md`，验证其中接口示例与实现一致

## 4. 导航与看板（app-shell / dashboard-layout）

- [x] 4.1 侧边栏与窄屏导航启用「AI 对话」「设置」两个入口并注册路由，验证两个路由可跳转且激活态正确
- [x] 4.2 Dashboard 的 AI 对话与学习提醒卡片改为真实入口与真实设置状态，移除两个占位组件，验证页面无占位标识且无横向溢出
- [x] 4.3 端到端验证：无头浏览器实跑 `/chat` 与 `/settings`，确认发送、降级、设置读取与保存均可用

## Workflow follow-up

- 全部任务完成并通过验证后，归档该 change（`openspec archive add-chat-and-settings --yes`），把 delta spec 合并进 `openspec/specs/`。

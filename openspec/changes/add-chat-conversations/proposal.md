# Proposal: add-chat-conversations

## Why

当前 AI 对话是**每个用户一条扁平消息流**：`chat_messages` 只按 `user_id` 过滤，所有问答混在同一条时间线里，前端只有一个「清空对话」按钮。用户问完一个话题想换个问题继续时，只能在旧上下文里硬聊——模型回放的 `CHAT_HISTORY_LIMIT` 条历史会把上一个话题带进新问题，答非所问；而想彻底断开又只能「清空对话」，把之前所有有价值的问答一并删掉。

现在正是补会话分组的时机：对话页的流式渲染、知识库引用、规则降级都已稳定并归档（`add-chat-streaming`、`add-knowledge-base-rag`），在其上叠加一层「会话」不会再牵动这些已验证的行为；同时 `chat_messages` 还没有任何会话字段，此时引入的迁移面最小。

## What Changes

- 新增会话实体：`chat_conversations` 表（归属用户、标题、创建时间、最后活跃时间），`chat_messages` 增加 `conversation_id` 外键，消息一律归属某个会话。
- 新增会话接口：`GET /api/chat/conversations`（列表，按最后活跃倒序，带 `limit` 默认 50、上限 200，不做分页）、`POST /api/chat/conversations`（新建空会话）、`DELETE /api/chat/conversations/{id}`（删除会话及其消息）。
- 发送接口改为**必须指定会话**：非流式 `POST /api/chat/messages` 与流式 `POST /api/chat/messages/stream` 的请求体新增 `conversation_id`（必填），消息写入该会话；跨用户或不存在的会话返回 404。
- 历史查询按会话收敛：`GET /api/chat/messages` 新增 `conversation_id` 查询参数，只返回该会话的消息；不再提供「取回该用户全部消息」的语义。
- **BREAKING**：`DELETE /api/chat/messages`（清空该用户全部对话记录）下线，改为逐会话删除；会话不存在时的行为由 204 改为 404。
- 多轮上下文改为**会话内回放**：回放给模型的最近若干条消息只取当前会话的，跨会话不串味。
- 存储上限改为**按会话计量**：`CHAT_MESSAGE_CAP` 从「单用户消息总量」改为「单会话消息总量」，超出裁掉该会话最旧的消息。
- 新增**会话数量上限** `CHAT_CONVERSATION_CAP`（默认 50）：新建会话导致超出上限时，连同消息删除最久未活跃的会话——存储有界，优先保留最近使用的内容。
- 新增**会话接口频率限制**：`POST /api/chat/conversations` 与发送接口同档（默认 `20/minute`），`DELETE /api/chat/conversations/{id}` 按默认档（`120/minute`）；超出时拒绝请求且不产生任何会话或消息变更。
- 会话标题自动生成：会话创建时标题为「新对话」，首条用户消息落库后用其内容前若干字符覆盖标题，无需用户手动命名。
- 前端对话页改为**会话列表 + 对话区**双栏：左侧列出历史会话（按最后活跃倒序）、顶部「新建对话」按钮、每条会话可删除；右侧展示当前会话消息并发送；当前会话 ID 同步到 URL 查询参数，刷新后仍在原会话。
- 已有扁平历史消息**不做迁移**：升级后旧 `chat_messages` 行按约定丢弃（当前为开发阶段，数据可丢弃），用户从空会话列表开始。

不做：手动重命名会话、会话搜索、置顶/归档、会话内消息编辑或删除、跨会话引用历史、导出对话、多端同步冲突处理、会话列表分页。

## Capabilities

### New Capabilities

- `chat-conversations`: 会话本身的生命周期与可见性——会话列表、新建会话、删除会话、标题自动生成、按最后活跃排序、会话数量上限与裁剪、新建/删除的频率限制，以及会话与其消息的归属与用户隔离。

### Modified Capabilities

- `ai-chat`: 消息的存储与查询从「按用户一条流」改为「按会话分组」——发送必须指定会话、历史按会话查询、多轮上下文只在会话内回放、存储上限按会话计量、原「清空全部对话」需求由逐会话删除取代。

## Impact

- 后端：`app/models.py`（新增 `ChatConversation`，`ChatMessage` 增 `conversation_id` 与索引）、`app/schemas.py`（会话出入参、`ChatSendIn` 增必填字段）、`app/routers/chat.py`（会话 CRUD、发送/历史按会话收敛、删除语义变更、列表 `limit`、上限裁剪、新端点限流）、`app/services/knowledge.py` 的 `ensure_schema`（新表与新列的幂等补齐、旧行清理）、`app/config.py`（`CHAT_MESSAGE_CAP` 语义说明、新增 `CHAT_CONVERSATION_CAP`）。
- 前端：`src/pages/ChatPage.tsx`（双栏布局、会话切换与新建）、`src/types.ts`（会话类型）、`src/api.ts`（无改动，复用 `api`/`streamSse`）。
- 测试：`tests/test_chat.py`（会话隔离、跨会话不串上下文、删除会话、404 场景、上限裁剪）、`tests/test_ownership.py`（新表归属校验）、`tests/test_csrf.py`（新端点跨站拦截）、`tests/test_auth.py`（注销连带清理）、`tests/test_knowledge_schema.py`（`ensure_schema` 行为变更后同步更新）。
- 文档：`docs/chat.md`（会话接口、发送必填 `conversation_id`、删除语义变更、两个上限与限流档位）、`docs/knowledge-base.md`（`ensure_schema` 行为描述）。
- 依赖：不新增依赖；无迁移工具，沿用 `create_all` + `ensure_schema` 的幂等补列模式。
- 数据：旧 `chat_messages` 行在升级后被丢弃（用户已确认当前数据可丢弃）。

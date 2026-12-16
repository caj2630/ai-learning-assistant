# Tasks

## 1. 数据模型与迁移

- [x] 1.1 `app/models.py` 新增 `ChatConversation`（`user_id` 外键级联、`title` 默认「新对话」、`created_at`、`updated_at`），`ChatMessage` 增 `conversation_id`（非空、外键级联）并加索引 `ix_chat_messages_conversation_id_id`。验证：`uv run python -c "from app.db import Base, engine; from app import models; Base.metadata.create_all(engine)"` 成功，且 `PRAGMA table_info(chat_messages)` 含 `conversation_id`
- [x] 1.2 `app/services/knowledge.py: ensure_schema` 补 `conversation_id` 列（不带外键），补列后执行 `DELETE FROM chat_messages WHERE conversation_id IS NULL` 并把删除行数写日志；**补列与清理都在 `PRAGMA table_info(chat_messages)` 非空（表存在）时才执行**，重复执行幂等。验证：造一张缺列且有数据的旧 `chat_messages` 表，跑 `ensure_schema` 后列已补、旧行清空；表不存在时不报错；再跑一次结果不变
- [x] 1.3 同步更新 `tests/test_knowledge_schema.py`：`_schema_engine` 造的旧表会被补列并清空行，`test_ensure_schema_backfills_null_citations` 改为给插入行带 `conversation_id`（验证回填仍生效），另加一条断言「无 `conversation_id` 的旧行被清空」；`test_ensure_schema_is_idempotent` / `test_ensure_schema_survives_missing_fts5` 的既有断言保持不变。验证：`uv run pytest tests/test_knowledge_schema.py -q` 全过
- [x] 1.4 `app/config.py` 新增 `chat_conversation_cap: int = 50`，并把 `chat_message_cap` 的说明改为「单会话消息存储上限」。验证：`uv run ruff check app` clean、启动时两个配置可读

## 2. 后端会话接口

- [x] 2.1 `app/schemas.py` 新增 `ChatConversationOut`（id/title/message_count/created_at/updated_at）与 `ChatConversationCreateOut`；`ChatSendIn` 增必填 `conversation_id: int = Field(ge=1)`。验证：`uv run pytest tests/test_chat.py -q` 中「未指定会话返回 422」的用例通过
- [x] 2.2 `app/routers/chat.py` 新增 `_get_owned_conversation(db, user, conversation_id)`，查不到或不属于当前用户统一 404。验证：单测断言他人会话/不存在会话在发送、历史、删除三处均返回 404
- [x] 2.3 新增 `GET /api/chat/conversations`：带 `limit` 查询参数（默认 50，`ge=1, le=200`），按 `updated_at` 倒序返回最近 N 个会话，消息条数用一次 `GROUP BY` 统计，不产生 N+1。验证：单测断言排序（发过新消息的会话排最前）、条数正确、`limit` 截断生效、空列表、未认证 401
- [x] 2.4 新增 `POST /api/chat/conversations`：创建标题为「新对话」的空会话并返回 201。验证：单测断言返回体标题与归属，随后查该会话历史为空列表
- [x] 2.5 新增 `DELETE /api/chat/conversations/{id}`：同一事务内先按 `conversation_id + user_id` 删消息再删会话，返回 204。验证：单测断言会话与消息均消失、他人会话 404、不存在 404
- [x] 2.6 下线 `DELETE /api/chat/messages`，并更新 `docs/chat.md` 的删除语义说明。验证：`uv run pytest -q` 中不再有依赖该路由的用例，旧路径请求返回 404/405
- [x] 2.7 限流：`POST /api/chat/conversations` 挂 `@limiter.limit(CHAT_LIMIT)`、`DELETE /api/chat/conversations/{id}` 挂 `@limiter.limit(DEFAULT_LIMIT)`（`app/limiter.py` 无 `default_limits`，不装饰即不限流）。验证：单测连续请求触发 429，断言超限时不创建会话、不删除任何数据
- [x] 2.8 会话上限：新建成功后若该用户会话数超过 `chat_conversation_cap`，连同消息删除最旧的会话（按 `updated_at` 升序），裁剪数量写日志。验证：单测把上限调小或直接造数据，断言最旧会话及其消息消失、其余会话与消息不受影响

## 3. 后端发送与历史按会话收敛

- [x] 3.1 `GET /api/chat/messages` 增必填 `conversation_id` 查询参数，只返回该会话消息、按正序。验证：单测断言两个会话的历史互不包含，未指定会话返回 422
- [x] 3.2 `send_message` 与 `stream_message` 先校验会话归属再落用户消息，消息带 `conversation_id`；`_history_for_model` 改为按会话取最近 N 条。验证：单测断言「新会话不带上其他会话历史」「跨用户会话发送 404 且无消息落库」，流式与非流式行为一致
- [x] 3.3 标题自动生成：会话标题仍为默认值时，用首条用户消息规整后截断到 30 字符覆盖 `title`，并更新 `updated_at`；已非默认值则只更新 `updated_at`。验证：单测断言首条消息改标题、后续消息不改、超长消息标题被截断且无换行、列表排序随之变化
- [x] 3.4 `_trim_storage` 改为按 `conversation_id` 裁剪；`_persist_assistant` 与 `_reply_events` 透传 `conversation_id`。验证：单测断言超出上限时只裁当前会话的最旧消息、其他会话不受影响；流式中断补存的消息带正确会话
- [x] 3.5 `tests/test_chat.py` 全量更新为会话语义（注意 `drain_and_close` 直接 `db.add(ChatMessage(...))` 的 helper 必须补 `conversation_id`，否则非空列会 IntegrityError），`tests/test_ownership.py` 补会话归属校验。验证：`uv run pytest -q` 全过、`uv run ruff check app tests` clean
- [x] 3.6 `tests/test_csrf.py` 补两条：跨站 `POST /api/chat/conversations` 与跨站 `DELETE /api/chat/conversations/{id}` 均返回 403，且会话未被创建/删除（两个端点都是无 body 的简单请求，正是 `csrf.py` 点名的风险类别）。验证：`uv run pytest tests/test_csrf.py -q` 全过
- [x] 3.7 补账号注销连带清理测试：注册 → 建会话并发送消息 → `DELETE /api/auth/me` → 直接查库断言 `chat_conversations` 与 `chat_messages` 无该用户残留（`delete_account` 依赖 `ON DELETE CASCADE`，旧库补的 `conversation_id` 无外键，消息靠 `user_id` 级联，需要测试兜住）。验证：`uv run pytest tests/test_auth.py -q` 全过

## 4. 前端会话列表与切换

- [x] 4.1 `src/types.ts` 新增 `ChatConversation` 类型；`src/pages/ChatPage.tsx` 改为双栏布局（左侧会话列表 + 右侧对话区），移除原「清空对话」按钮与 `clearMutation`。验证：`npm run build` 通过
- [x] 4.2 会话列表查询 `['chat','conversations']`、当前会话消息查询 `['chat','messages', conversationId]`（`enabled` 依赖会话 ID），当前会话 ID 同步到 URL `?c=`。验证：列表加载后自动选中最近会话；URL 里的会话不在列表中时回退第一条并 `replace` 写回 URL
- [x] 4.3 「新建对话」按钮：创建成功后写入列表缓存并设为当前会话，消息区显示欢迎态与快捷提问。验证：`npm run build` + `npm run lint` 0 error
- [x] 4.4 删除会话：二次确认后删除，成功后更新列表缓存并切换会话；删除当前会话时清空对应消息缓存。验证：手工走查代码路径 + 构建通过
- [x] 4.5 发送流程接入会话：流式与非流式请求体带 `conversation_id`，`commit` 写入按会话区分的 query key，发送成功后 `invalidateQueries(['chat','conversations'])` 刷新标题与排序；`?q=` 快捷提问在无会话时先新建会话再发送。验证：`npm run build` + `npm run lint` 0 error

## 5. 集成验证

- [x] 5.1 启动后端做冒烟：新建会话 → 流式发送 → 列表标题与排序更新 → 新建第二个会话发送 → 两会话历史互不串 → 删除其中一个会话。验证：curl 逐条执行并核对响应，删除后该会话历史返回 404
- [x] 5.2 浏览器实跑 `/chat`：切换会话、新建、删除、刷新页面后仍在原会话。验证：截图核对，无控制台报错、无横向溢出
- [x] 5.3 更新文档：`docs/chat.md`（会话接口与 `limit`、发送/历史必填 `conversation_id`、删除语义变更、`CHAT_MESSAGE_CAP` 改为按会话、新增 `CHAT_CONVERSATION_CAP`、两个新端点的限流档位、旧消息丢弃说明）与 `docs/knowledge-base.md`（`ensure_schema()` 行为描述补 `conversation_id` 补列与旧行清理）。验证：文档中的 curl 示例按原样可执行

## Workflow follow-up

- 归档：`openspec validate add-chat-conversations --strict` 通过后执行 `openspec archive add-chat-conversations --yes`，把 delta 合并进 `openspec/specs/chat-conversations/`（新建）与 `openspec/specs/ai-chat/`（修改）。
- 发布注意：前后端必须同版本发布（旧前端不带 `conversation_id` 会收到 422）；升级前建议备份 `app.db`，`ensure_schema` 会丢弃全部旧扁平消息。

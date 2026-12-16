# Design: add-chat-conversations

## Context

现状（详见 proposal.md 的 Why）：`chat_messages` 只有 `user_id`，一个用户的全部问答是一条扁平时间线。相关实现集中在三处：

- `app/routers/chat.py`：`GET/POST/DELETE /api/chat/messages`、`POST /api/chat/messages/stream`、`GET /api/chat/context`；`_history_for_model` 按 `user_id` 取最近 N 条回放；`_trim_storage` 按 `user_id` 裁剪；流式生成器 `_reply_events` 用 `SessionLocal()` 自开会话落助手消息（请求级 `db` 在响应体发完就关闭）。
- `app/models.py`：`ChatMessage`（`user_id` / `role` / `content` / `generated_by` / `citations` / `created_at`），索引 `ix_chat_messages_user_id_id`。
- 前端 `src/pages/ChatPage.tsx`：单栏，react-query 键 `['chat','messages']`，用 `streamSse` 增量渲染。

约束：

- 项目**没有迁移工具**，建表靠 `create_all()`，补列靠 `app/services/knowledge.py: ensure_schema()` 的幂等 `ALTER TABLE`（`main.py` 的 lifespan 里 `create_all()` → `ensure_schema(engine)`）。
- SQLite + `PRAGMA foreign_keys=ON`；`chat_messages` 无 FTS 索引（只有知识库有），删除会话不涉及索引清理。
- 认证是 Cookie Session，`get_current_user` 注入 `User`；所有查询都必须带 `user_id` 过滤。
- 流式路径的语义（meta/delta/done/error、中断保留、降级、限流）已在 `openspec/specs/ai-chat` 固定，本设计**不改动**这些语义，只给它们加上会话维度。

## Goals / Non-Goals

**Goals**：消息归属会话；发送/历史/回放/裁剪全部按会话收敛；会话可列出、新建、删除；标题自动生成；前端双栏可切换会话并把当前会话同步到 URL；旧扁平消息在升级时一次性丢弃。

**Non-Goals**：不做重命名、搜索、置顶、归档、导出；不做消息级编辑/删除；不做跨会话上下文；不改流式事件协议；不引入迁移工具或新依赖；不做游标分页（列表只按 `limit` 截断）。

## Decisions

### 1. 数据模型：新增 `chat_conversations`，`chat_messages` 加 `conversation_id`

```
chat_conversations
  id            PK
  user_id       FK users.id ON DELETE CASCADE, index
  title         VARCHAR(60) NOT NULL DEFAULT '新对话'
  created_at    DATETIME
  updated_at    DATETIME   -- 最后活跃时间，列表排序依据

chat_messages
  ... 现有列
  conversation_id  FK chat_conversations.id ON DELETE CASCADE, index
  索引 ix_chat_messages_conversation_id_id (conversation_id, id)
```

`conversation_id` 在模型上声明为**非空**（新库由 `create_all` 建出带外键的列）。保留原 `ix_chat_messages_user_id_id`（历史/裁剪仍需按用户兜底，且删除账号时按用户清理）。

替代方案：给 `chat_messages` 加一个 `topic` 字符串字段做软分组——放弃，因为软分组无法约束「消息必须属于且仅属于一个会话」，也无法可靠级联删除。

### 2. 列表排序用 `updated_at`，而不是查每条会话的最后一条消息

会话列表要按「最后活跃」倒序。用 `chat_conversations.updated_at` 排序 + 一次 `GROUP BY conversation_id` 的 `COUNT(*)` 拿消息条数，整个列表两条 SQL 搞定，避免对每个会话各发一次 `ORDER BY id DESC LIMIT 1`（N+1）。

`updated_at` 在每次写入消息（用户消息落库时）一起 `UPDATE`，用一条按主键的 `UPDATE` 语句，不做「读出来改对象再提交」。

列表接口另带 `limit` 查询参数（默认 50，`ge=1, le=200`），只返回最近活跃的 N 个会话，**不做游标分页**：会话总量被 `CHAT_CONVERSATION_CAP`（默认 50，见决策 12）压在有界范围内，列表长度天然可控，翻页带来的复杂度换不来实际收益。

### 3. 标题生成：首条用户消息落库时同步覆盖

会话创建时 `title='新对话'`。发送消息时若会话标题仍为默认值，就把这条消息内容规整后（去控制字符、换行折叠为空格、去首尾空白）截断到 30 字符写回 `title`；标题已非默认值则不动。这样「后续消息不改写标题」自然成立，不需要额外记录「是否已生成标题」的字段——用默认值本身当标记。

不做 LLM 摘要生成标题：多一次模型调用会让发送路径变慢且可能失败，与「发送失败不影响会话」的简洁性相悖；截断首句在对话场景里足够辨识。

### 4. 发送/历史接口的会话校验集中在一个 helper

新增 `_get_owned_conversation(db, user, conversation_id) -> ChatConversation`：查不到或 `user_id` 不匹配统一 `HTTPException(404, "会话不存在")`。发送（非流式 + 流式）、历史查询、删除四处共用。**用 404 而不是 403**：不泄露「这个 id 存在但属于别人」。

`ChatSendIn` 新增 `conversation_id: int`（必填，`Field(ge=1)`），历史查询 `GET /api/chat/messages?conversation_id=` 用 `Query(ge=1)` 必填。缺失时 FastAPI 直接给 422，满足 spec 的「未指定会话 → 拒绝且不落库」，且发生在任何 DB 写入之前。

### 5. 流式路径：把 `conversation_id` 透传进生成器

`_reply_events` 与 `_persist_assistant` 增加 `conversation_id` 参数，助手消息在自开的 `SessionLocal()` 里带上该字段；`finally` 里的中断补存同样带上。`_history_for_model` 的过滤条件从 `user_id` 换成 `conversation_id`（`user_id` 仍保留，双条件更安全）。

流开始前的 404/422/429 依旧在 `StreamingResponse` 返回前抛出，不产生任何消息记录——这一点与现有实现一致，只需保证会话校验放在 `db.add(user_message)` 之前。

### 6. 裁剪改为按会话

`_trim_storage(db, conversation_id)`：保留该会话最新 `CHAT_MESSAGE_CAP` 条，删掉更旧的。`CHAT_MESSAGE_CAP` 的语义从「单用户总量」变为「单会话总量」，值不变（默认 200）。因为会话之间独立，删一个会话的旧消息不影响其他会话，也不需要再按用户兜底。

### 7. 删除会话：显式删消息 + 删会话，同一事务

`DELETE /api/chat/conversations/{id}`：先 `DELETE FROM chat_messages WHERE conversation_id = ? AND user_id = ?`，再删会话行，一个事务提交。**不依赖数据库级联**——原因见第 8 条：升级后的旧表是通过 `ALTER TABLE ADD COLUMN` 补的列，没有外键约束，级联不会生效；显式删除在新旧表上行为一致。

`DELETE /api/chat/messages` 下线（不再注册该路由），与 spec 的 REMOVED 对应。

### 8. 迁移：`ensure_schema` 补列 + 一次性丢弃旧消息

项目无迁移工具，沿用既有幂等补列模式，在 `ensure_schema` 里追加：

1. `PRAGMA table_info(chat_messages)` 缺 `conversation_id` → `ALTER TABLE chat_messages ADD COLUMN conversation_id INTEGER`（**不带外键**，SQLite 的 `ADD COLUMN` 不支持补外键约束；新库由 `create_all` 建出带外键的表，旧库靠应用层保证引用完整性）。
2. 补列后执行 `DELETE FROM chat_messages WHERE conversation_id IS NULL` —— 丢弃全部旧扁平消息（用户已确认开发阶段数据可丢弃）。这同时让「非空」在旧库上事实上成立。
3. 新表 `chat_conversations` 由 lifespan 里的 `create_all()` 负责创建（它先于 `ensure_schema` 执行）。

步骤全部幂等：第二次启动时列已存在、`conversation_id IS NULL` 的行已为空。

两个实现约束：

- **补列与清理都必须在「表存在」的前提下执行**（`PRAGMA table_info(chat_messages)` 返回空时整体跳过），否则空库或半初始化库启动时会报 `no such table`。现有 `citations` 补列用的就是 `if columns and not has_citations` 这个保护，新逻辑沿用同一形状。
- **既有测试要跟着改**：`tests/test_knowledge_schema.py` 手工造「没有 `conversation_id` 的旧表」并插入旧行来验证 citations 回填，补列后这些行会被清空，回填断言必然失败。这不是实现缺陷，而是「丢弃旧消息」这一决策的必然结果——旧行不再需要靠 citations 回填来避免 500。测试同批次更新（见 tasks 1.3），不把失败留到后面。

不做「把旧消息塞进一个默认会话」：那需要在补列后做一次性的数据回填 + 造会话行，逻辑更绕且用户明确选择丢弃。

### 9. 前端：双栏 + URL 同步 + 独立 query key

- 会话列表 `useQuery(['chat','conversations'])`；当前会话消息 `useQuery(['chat','messages', conversationId])`，`enabled: !!conversationId`。
- 当前会话 ID 放 URL 查询参数 `?c=<id>`（`useSearchParams`），刷新/分享后仍在原会话；列表加载完成后，若 URL 无 `c` 则自动选中列表第一条（最近活跃），若 URL 的 `c` 不在列表里（已删除/不属于自己）则回退到第一条。
- 「新建对话」：`POST /api/chat/conversations` 成功后把返回的会话写进列表缓存并设为当前会话，消息区显示欢迎态与快捷提问。
- 删除会话：确认后 `DELETE`，成功后从列表缓存移除并切换到新的第一条；删的是当前会话时清空消息缓存。
- 发送成功后除了写消息缓存，同时 `invalidateQueries(['chat','conversations'])` 刷新标题与排序（标题在首条消息后才生成，列表必须刷新）。
- 流式发送逻辑整体平移：把 `streamSse` 的 body 加上 `conversation_id`，`commit` 写入按会话区分的 query key；中断、404/405 回退非流式、`?q=` 快捷提问自动发送等现有行为保持不变（`?q=` 场景：若当前没有会话，先自动新建一个再发送）。

### 10. 不做「自动新建会话」的兜底

发送时缺会话就 422，不在服务端隐式创建。隐式创建会让「会话」变成副作用，前端状态与 URL 难以对齐，出错时也不好排查。前端负责在建会话后再发送。

### 11. 限流：新建会话挂 `CHAT_LIMIT`，删除会话挂 `DEFAULT_LIMIT`

`app/limiter.py` 的 `Limiter(key_func=...)` **没有 `default_limits`**，没挂 `@limiter.limit` 的端点完全不限流——新增的两个会话端点必须显式装饰，否则可以被无限调用。

- `POST /api/chat/conversations`：每调一次写一行、且可能触发裁剪，与发送同属写操作，挂 `CHAT_LIMIT`（默认 `20/minute`）。
- `DELETE /api/chat/conversations/{id}`：成本低但仍是状态变更，挂 `DEFAULT_LIMIT`（默认 `120/minute`）。

限流在路由层生效，超出返回 429 且不创建会话、不删除任何数据——与发送接口的既有语义一致。`GET /api/chat/conversations` 是读接口，不额外限流。

### 12. 会话数量上限：`CHAT_CONVERSATION_CAP`（默认 50）

新建会话成功后，若该用户的会话数超过上限，连同消息删除**最旧**的会话（按 `updated_at` 升序），裁剪数量写日志。语义与 `CHAT_MESSAGE_CAP` 裁掉最旧消息保持一致：存储有界，优先保留最近使用的内容。

替代方案：

- **达到上限就拒绝新建（409）**——放弃。「想开个新话题」是正常主流程，被拒会直接卡住用户。
- **不设上限**——放弃。会话表与列表接口无界增长，也让决策 2 的列表 `limit` 失去意义（被截断的会话永远翻不到）。

上限值与列表默认 `limit` 取同一个数（50），列表默认展示的正好是全部存活会话，不会出现「列表里有、但已经被裁掉」的错位。

## Risks / Trade-offs

- **[旧表没有外键，删除会话可能留下孤儿消息]** → 删除会话时显式先删消息（第 7 条），不依赖级联；账号注销路径仍按 `user_id` 清理。
- **[丢弃旧消息不可逆]** → 升级前若想留档，先备份 `app.db`；`ensure_schema` 的清理只在补列那一次执行，日志里明确记录删了多少行。
- **[`ALTER TABLE` 补列与 `create_all` 的列定义不一致（无外键）]** → 应用层保证引用完整性；差异只在旧库上存在，新库不受影响。
- **[列表自动选中与 URL 不同步，出现「当前会话不存在」]** → 列表加载后做一次校正（URL 的 `c` 不在列表里就回退第一条），并把 `c` 用 `replace` 写回 URL。
- **[发送成功后列表标题/排序变化导致界面跳动]** → 仅 `invalidate` 列表查询，不动消息缓存；列表项按 `updated_at` 倒序，首条消息发送后当前会话自然上浮。
- **[`CHAT_MESSAGE_CAP` 语义变更]** → 单会话 200 条对单次对话足够；若某个会话长期使用，旧消息仍会被裁掉——与现有行为一致，只是范围变窄。
- **[删除会话是破坏性操作]** → 前端二次确认；删除后不可恢复（不做软删除）。
- **[会话上限静默删掉最旧会话]** → 上限取 50 且与列表默认 `limit` 一致，用户不会在列表里看到已被裁掉的会话；裁剪写日志，便于事后排查；单个会话被裁掉时前端不会报错（只影响列表）。
- **[`ensure_schema` 改动打破既有 schema 测试]** → 同批次更新 `tests/test_knowledge_schema.py`（tasks 1.3），并把「表存在」保护写进实现，避免空库启动报错。

## Migration Plan

1. 后端先上：新增模型/接口/校验，旧 `DELETE /api/chat/messages` 下线。此时前端未发布，旧前端会因发送缺 `conversation_id` 得到 422 —— 前后端需**同版本发布**（本项目前后端同仓同步部署，可接受）。
2. 升级时 `ensure_schema` 自动补列并丢弃旧消息，日志记录删除行数；升级前建议备份 `app.db`。
3. 回滚：前端改回不带 `conversation_id` 调用即可恢复发送，但旧扁平消息已被删除，历史从空开始；数据层面不可回滚，代码层面可。

## Open Questions

无。会话必填、标题规则、删除语义、迁移策略都已在 specs 中固定。

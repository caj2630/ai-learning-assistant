# Design: reuse-empty-chat-conversation

## Context

`add-chat-conversations` 已经把对话改成分会话存储，并提供了三个会话接口。当前 `POST /api/chat/conversations`（`app/routers/chat.py: create_conversation`）的实现是**无条件创建**：

```
now = utcnow()
conversation = ChatConversation(user_id=..., title="新对话", created_at=now, updated_at=now)
db.add(conversation); db.flush()
_trim_conversations(db, user.id)
db.commit()
```

因此每点一次「新建对话」就多一条空会话。前端 `ChatPage.tsx` 的 `createMutation` 直接 `POST`，`send()` 在 `currentId === null` 时也会先建一个会话——两条路径都会堆积空会话。

约束与既有事实：

- 空会话的标题是 `CONVERSATION_TITLE_DEFAULT`（"新对话"），首条用户消息落库时由 `_touch_conversation` 覆盖标题；标题在模型上是 `String(60)`、默认值就是「未命名」标记。
- 消息表 `chat_messages` 上有 `conversation_id`（新库带外键、旧库靠 `ensure_schema` 补列、**没有外键**），因此删除会话必须显式先删消息（`delete_conversation` 已这样做）。
- `POST /api/chat/conversations` 挂了 `@limiter.limit(CHAT_LIMIT)`，路由层限流在进入函数体前生效。
- 会话上限 `_trim_conversations(db, user_id)` 在新建后按 `updated_at` 倒序保留前 N 个，删掉其余。
- 列表接口 `GET /api/chat/conversations` 是纯读接口，带 `limit`（默认 50）。
- 项目没有迁移工具，本变更**不需要任何 schema 改动**。

## Goals / Non-Goals

**Goals**：新建会话变为幂等——已存在空会话时复用最近活跃的一个，并清理其余空会话，使「一个用户最多一个空会话」在一次请求内成立；不含消息的会话才叫空会话；含消息的会话绝不被触碰。

**Non-Goals**：不在列表接口里做任何写操作；不隐藏列表中的空会话；不做空会话定时过期；不给「空会话唯一」加强一致约束（唯一索引 / 串行化锁）；不改删除接口、不改发送接口、不改限流档位、不改 schema。

## Decisions

### 1. 「空会话」的判据是「没有任何消息」，不是标题

用 `NOT EXISTS (SELECT 1 FROM chat_messages WHERE conversation_id = c.id)` 判定，**不**用 `title == CONVERSATION_TITLE_DEFAULT`。

理由：标题只是「尚未命名」的标记，由 `_title_from` 从首条消息生成。`_title_from` 在规整后为空时**回退到默认值**（`cleaned[:30] or CONVERSATION_TITLE_DEFAULT`），所以存在「有消息、但标题仍是『新对话』」的会话。用标题判断会把这类会话误判为空会话——复用它会把新话题接在旧上下文后面，正是本次要避免的串味；清理它会**删掉真实消息**。消息条数是唯一可靠的事实。

替代方案：给 `chat_conversations` 加一个 `is_empty` 布尔列或 `first_message_at` 时间戳——放弃。需要 schema 改动与迁移，而空会话可由消息表直接判定，多一列就多一处可能与事实不一致的状态。

### 2. 复用哪一个：最近活跃的那一个

存在多个空会话时，取 `ORDER BY updated_at DESC, id DESC` 的第一个。空会话从未收到消息，其 `updated_at` 就是创建时间，所以这等价于「最近创建的那个」——也就是用户上一次点「新建对话」留下的、视觉上最靠前的那个。复用它比复用更旧的更符合直觉。

### 3. 清理：复用时删掉该用户其余全部空会话，用**单条原子 DELETE**

删除除被复用者之外的所有空会话，语句形状是**一条** SQL，判据与删除在同一条语句内求值：

```sql
DELETE FROM chat_conversations
WHERE user_id = :uid
  AND id != :reused_id
  AND NOT EXISTS (
        SELECT 1 FROM chat_messages
        WHERE chat_messages.conversation_id = chat_conversations.id)
```

**不预查 id 列表，也不单独执行 `DELETE FROM chat_messages`。** 这一点与 `delete_conversation`（显式先删消息再删会话）的形状不同，原因是并发安全：

- 「先查 id 列表、再按 id 删会话、再显式删消息」的三步写法，判据在第一步求值、删除在第二三步执行，中间存在窗口。另一个请求在这个窗口里往被判定为空的会话写入了消息，显式删消息那一步会**把这条真实消息删掉**（实测复现：判据查到空会话 → 并发提交一条消息 → 显式删消息 → 消息消失）。
- 单条 `DELETE` 在 SQLite 中是原子的（隐式事务、持写锁），`NOT EXISTS` 子查询在同一条语句内求值，不存在「判据已过期」的窗口；会话有消息就不会被删。
- 判据成立时该会话按定义没有任何消息，所以不需要补一条删消息语句——`delete_conversation` 显式删消息是因为**它删的会话可能有消息**，这里的删除条件本身已经排除了这种情况。

旧库补的 `conversation_id` 没有外键：若某请求在会话被删**之后**才写入消息，会留下孤儿消息。这与 `delete_conversation` 的既有并发行为同源，不在本变更范围内扩大或缩小。

这是用户明确选的方案（复用并清理其余空会话）：存量堆积的空会话在**下一次点「新建对话」时**被一次性收敛，不需要写一次性清理脚本。

**只在新建接口里做**，列表接口保持纯读——读接口删数据会让「刷新一下列表，条目自己少了」这种行为无法排查，也让 GET 带上副作用（缓存/重试语义都变脏）。

替代方案：

- **只复用、不清理**——放弃。存量堆积的空会话永远留在列表里，「最多一个空会话」在不变量层面不成立，用户仍会看到一串「新对话」。
- **在列表接口里过滤空会话**——放弃。前端就再也选不中、删不掉存量空会话，脏数据被永久隐藏。
- **一次性脚本清理存量**——放弃。清理逻辑反正要在新建路径里写一次，脚本只是把它提前跑一遍，还多一份要维护的代码。

### 4. 状态码：复用 `200`，创建 `201`

路由装饰器保留 `status_code=201`，函数签名注入 `response: Response`，复用分支里把 `response.status_code` 改成 `200`（FastAPI 的惯用做法，无需手写 `JSONResponse`，`response_model` 仍然生效）。响应体结构在两个分支完全一致。

理由：HTTP 语义上 `201 Created` 表示「本次请求创建了新资源」，复用时并没有创建，返回 `201` 会让任何按状态码判断「是否新建」的客户端（监控、测试、未来的其他前端）得到错误结论。这是一次**轻度 BREAKING**：只读 body 的客户端不受影响（本项目的前端 `api()` 只看 `response.ok`，200/201 都通过）。

替代方案：两个分支都返回 `200`——放弃。那会让「创建」也丢掉 201，与既有 spec 的「新建空会话」场景不符，且老测试断言的 201 会全线失败。

### 5. 复用路径不触发会话上限裁剪

`_trim_conversations` 只在**创建**分支调用。复用不增加会话数，裁剪没有意义；清理反而让会话数变少。若在复用分支也调用，会出现「已达上限时点新建对话 → 复用了空会话 → 却把最久未活跃的有内容会话删了」这种反直觉的损失。

### 6. 清理与复用同事务，一次提交

顺序：查空会话列表 → 有则（复用第一个 + 删其余）→ 无则创建 → `commit()`。整个过程一个事务，不做中间提交。

理由：清理是破坏性操作，中途失败必须整体回滚，不能留下「删了一半空会话」的状态。

### 7. 并发：接受「最终一致」，不加唯一约束

两个并发请求可能都判定「没有空会话」而各创建一个，短暂出现两个空会话。**不做**强一致保证：

- 数据库层面无法表达这个约束——「空」是跨表的 `NOT EXISTS` 条件，SQLite 的部分唯一索引（partial unique index）只能索引本表列，无法引用 `chat_messages`。
- 应用层面加串行锁（`BEGIN IMMEDIATE` / 进程内互斥）会让每次新建都争抢写锁，代价与收益不匹配——多出来的那个空会话是**无害**的：下次新建时会被清理掉，用户也可以手动删。

因此不变量是「**新建接口返回后**，该用户最多一个空会话」，而不是「任何时刻」。这一点写进 spec 的措辞里（连续新建不堆积空会话），避免实现时过度设计。

### 8. 限流不变

复用分支虽然多数是读，但清理分支是写，且限流装饰器在进入函数体之前生效、无法按分支区分。保持 `@limiter.limit(CHAT_LIMIT)`（`20/minute`）不变——它同时是「清理动作」的频率闸门，防止有人反复调用把空会话当垃圾桶反复造删。

### 9. 前端：调用方式不变，成功后刷新列表

`ChatPage.tsx` 的「新建对话」按钮与 `send()` 里的自动建会话**都不改**，仍然 `POST /api/chat/conversations` 并使用返回的会话——收敛逻辑全在服务端，前端不需要知道「新建」还是「复用」。

唯一要改的是 `createMutation.onSuccess`：现在它把返回的会话直接 `setQueryData` 前插进列表缓存。复用 + 清理后，被清理掉的空会话服务端已经没有了，只写缓存会让列表里残留**已被删除的会话条目**，点进去就是 404。改为：

1. `selectConversation(created.id)` 选中返回的会话；
2. `invalidateQueries(['chat','conversations'])` 让服务端重新给出权威列表（顺序、条数、清理结果都以服务端为准）。

不在前端本地去重或预先判断「列表里已有空会话」——前端缓存可能过期、也可能与他人操作不同步，服务端幂等才是唯一可信的收敛点。前端做一遍只是把同一逻辑写两遍。

### 10. 空会话的两个来源，与清理的唯一触发点

空会话只有两种来源：

1. **新建接口创建**（本变更后：仅在没有空会话时创建）。
2. **`_trim_storage` 把消息删光**：`chat_message_cap` 被配成 `0` 时，`keep_ids` 为空、`len(keep_ids) < cap` 不成立，代码会执行 `DELETE FROM chat_messages WHERE conversation_id = ? AND id NOT IN ()`——SQLAlchemy 把空 `NOT IN` 渲染成永真条件，**该会话的消息被全部删光**（实测确认），它随即变成空会话。默认值 200 不会触发，但 `app/config.py` 对 `chat_message_cap` 没有下界校验，配成 `0` 就会让有内容的会话被本变更的清理删掉。

第 2 种来源不在本变更的修复范围内（属 `add-chat-conversations` 的既有缺陷），但本变更的清理会**放大**它的后果，因此 tasks 1.6 要求给 `chat_message_cap` 加 `ge=1` 校验。

**清理只有一个触发点：调用 `POST /api/chat/conversations`。** 发送消息、查询列表、删除会话都不触发清理。因此存量堆积的空会话只会在用户**主动点「新建对话」**（或 `send()` 在 `currentId === null` 时自动建会话）时收敛；用户打开页面后列表自动选中第一条、直接打字发送，全程不调用新建接口，存量空会话会原样留在列表里。这是「读接口不做写操作」这条约束的直接结果，`GET /api/chat/conversations` 保持纯读。

### 11. 与 `add-chat-conversations` 的归档顺序

本变更的 delta spec 目标是 `chat-conversations`，而该能力目前只存在于**尚未归档**的 `add-chat-conversations` 里（`openspec/specs/` 下还没有 `chat-conversations/spec.md`）。因此必须**先归档 `add-chat-conversations`**，再归档本变更——否则 MODIFIED 的目标不存在，delta 无处合入。

两个变更之间没有代码冲突（`add-chat-conversations` 已 27/27 完成、未提交），但工作区是同一份未提交的改动，归档动作只动 `openspec/` 目录，不影响代码。

## Risks / Trade-offs

- **[复用错会话导致上下文串味]** → 判据用「无消息」而非标题（决策 1），并给「有消息但标题仍是默认值」的会话补测试。
- **[清理误删有消息的会话]** → 清理用单条原子 `DELETE ... WHERE NOT EXISTS`（决策 3），判据与删除在同一条语句内求值，不预查 id 列表、不单独删消息；补「含消息的会话不受影响」测试。
- **[并发下短暂出现两个空会话]** → 接受（决策 7），下次新建即收敛；不引入唯一索引或串行锁。
- **[并发写入的消息被清理误删]** → 单条原子 `DELETE` 消除了「判据求值 → 删除」之间的窗口；实测「先查 id 再删」的三步写法会把并发提交的消息删掉，这正是不能沿用 `delete_conversation` 形状的原因。
- **[`chat_message_cap=0` 把有内容会话变成空会话并被清理]** → 本变更的清理会放大这个既有缺陷；tasks 1.6 给 `chat_message_cap` 加 `ge=1` 下界校验。
- **[存量空会话不会自动收敛]** → 清理只在新建接口触发（决策 10）；用户不点「新建对话」时列表保持原样。不在列表接口里加写操作——读接口删数据无法排查，也让 GET 带上副作用。
- **[存量会话数超过 `chat_conversation_cap` 时复用不会收敛]** → 复用分支不调 `_trim_conversations`（决策 5）；若把上限从 50 调小到 10，存量 50 个会话在复用时不会被裁到 10，只有下次真正**创建**会话时才裁。调小上限后需要新建一次会话才会生效。
- **[200/201 状态码变化影响既有客户端]** → 响应体不变；本项目前端只判断 `response.ok`；文档写明语义变化。既有测试里断言 201 的用例需要按「首次创建 201、复用 200」调整。
- **[前端列表残留已清理的会话]** → `onSuccess` 改为 `invalidate` 而非只写缓存（决策 9），并 `removeQueries` 清掉被清理会话的消息缓存；验收时点一次新建后刷新列表，确认条目数与库一致。
- **[限流把复用也挡住，用户连点几次就 429]** → 复用仍挂 `CHAT_LIMIT`（20/minute），与现状一致；20 次/分钟的余量对「点几下新建」足够，且清理是写操作需要闸门。

## Migration Plan

1. 无 schema 改动、无数据迁移。
2. 前后端同版本发布（前端只需 `onSuccess` 改刷新列表；若前端未更新，行为仍正确——只是列表里会残留被清理的会话条目，刷新页面即恢复）。
3. 回滚：把 `create_conversation` 改回无条件创建即可，代码层面完全可逆；被清理掉的空会话本就无消息，无需恢复。

## Open Questions

无。判据、复用目标、清理范围、状态码、并发取舍都已在上面固定。

# AI 对话（chat）

对话按**会话**分组：每条消息属于且只属于一个会话，会话之间上下文互不串味。

## 会话接口

```bash
# 会话列表（按最后活跃倒序，默认最多 50 条）
curl -b cookies.txt http://localhost:8000/api/chat/conversations

# 新建空会话（标题为「新对话」）；已存在空会话时复用它，不再新建
curl -b cookies.txt -X POST http://localhost:8000/api/chat/conversations

# 删除会话及其全部消息
curl -b cookies.txt -X DELETE http://localhost:8000/api/chat/conversations/3
```

列表每条形如 `{"id": 3, "title": "这周该优先复习哪一科？", "message_count": 2, "created_at": "…", "updated_at": "…"}`。

行为约定：

- **排序**：`updated_at` 倒序；会话收到新消息时刷新 `updated_at`，最近用过的排最前。
- **标题**：新建时为「新对话」；首条用户消息落库后用其内容前 30 字符覆盖（换行折叠为空格），
  后续消息不再改写标题。
- **删除**：同一事务内先删消息再删会话，返回 `204`；会话不存在或属于他人返回 `404`。
- **条数上限**：单用户最多保留 `CHAT_CONVERSATION_CAP`（默认 50）个会话，新建时超出则连同消息
  删除最久未活跃的会话。
- **限流**：新建走 `RATE_LIMIT_CHAT`（默认 `20/minute`），删除走 `RATE_LIMIT_DEFAULT`
  （默认 `120/minute`）；超限返回 `429` 且不产生任何会话或消息变更。
- **隔离**：会话与其消息都按 `user_id` 过滤，删除账号时随 `users` 级联删除。

### 新建会话是幂等的

连点「新建对话」不会堆出一串空会话——同一时刻一个用户最多只有一个**空会话**（不含任何消息）。

```bash
# 第一次：真的创建，返回 201
curl -b cookies.txt -X POST http://localhost:8000/api/chat/conversations
# 第二次：复用同一个会话，返回 200，id 与第一次相同
curl -b cookies.txt -X POST http://localhost:8000/api/chat/conversations
```

- **判据是「不含任何消息」，不是标题**。标题只是「尚未命名」的标记：首条消息规整后为空时会回退到
  默认值，所以存在「有消息但标题仍是『新对话』」的会话，按标题判断会误删它的真实消息。
- **复用哪一个**：存在多个空会话时取最近活跃的那个（`updated_at` 倒序），创建时间与最后活跃时间都不改。
- **复用时清理其余空会话**：除被复用的那个，其余空会话连同记录一并删除（空会话没有消息，不丢数据）。
  清理是单条 `DELETE ... WHERE NOT EXISTS` 语句，判据与删除在同一条语句内求值——并发请求在两者之间
  提交的消息不会被误删。含消息的会话一律不受影响。
- **复用不触发会话上限裁剪**：会话数没有增加，不会因此删掉任何有内容的会话。
- **清理只在新建接口触发**：列表查询与发送消息都不会删会话，所以存量空会话要等下次调用新建接口才收敛。
- **状态码**：创建返回 `201`，复用返回 `200`；响应体结构一致。

## 消息接口

```bash
# 某个会话的历史消息（按时间正序，最多 100 条）
curl -b cookies.txt 'http://localhost:8000/api/chat/messages?conversation_id=3'

# 发送消息，返回用户消息与助手回复
curl -b cookies.txt -X POST http://localhost:8000/api/chat/messages \
  -H 'Content-Type: application/json' \
  -d '{"content":"这周该优先复习哪一科？","conversation_id":3}'

# 查看助手能看到的数据（用于自查回答依据）
curl -b cookies.txt http://localhost:8000/api/chat/context
```

`conversation_id` **必填**：发送（流式与非流式）与历史查询都必须在请求里指明会话，
缺失返回 `422`；会话不存在或属于他人返回 `404`，两种情况都不产生任何消息记录。

发送成功返回 `201`，body 形如：

```json
{
  "user_message": {"id": 1, "role": "user", "content": "…", "generated_by": "llm", "created_at": "…"},
  "assistant_message": {"id": 2, "role": "assistant", "content": "…", "generated_by": "rules", "created_at": "…"}
}
```

`generated_by` 为 `llm` 表示模型生成，`rules` 表示模型不可用时的规则兜底。

## 消息时间与 token 用量

每条消息都带 `created_at`（**无时区的 UTC**，如 `2026-12-17T08:03:52`）。前端必须按 UTC 解析——
`new Date("2026-12-17T08:03:52")` 会被当成本地时间，差出一个时区偏移（见 `src/lib/datetime.ts`）。

助手消息额外带三个 token 字段：

```json
{
  "id": 12,
  "role": "assistant",
  "content": "…",
  "generated_by": "llm",
  "prompt_tokens": 120,
  "completion_tokens": 45,
  "total_tokens": 165,
  "created_at": "2026-12-17T08:03:52"
}
```

行为约定：

- **取自供应商的 `usage`**：非流式读响应体里的 `usage`；流式在请求里带
  `stream_options: {"include_usage": true}`，用量随最后一个 chunk 到达。
- **供应商拒绝该字段时自动重试**：部分 OpenAI 兼容端点对未知字段返回 `400` / `422`，
  此时会在**尚未推送任何内容**的前提下去掉该字段重发一次，回复照常流式返回，只是没有用量。
- **未知就是 `null`，不是 `0`**：规则兜底回复、中断的流、不返回 `usage` 的供应商，
  以及本列加入之前写入的历史消息，三个字段都是 `null`。
- **用户消息恒为 `null`**：用量记的是这次回答花掉的 token，提问本身不计。
- **落库**：用量随助手消息一起写入 `chat_messages`，刷新页面后仍在。
  升级时由 `ensure_schema()` 幂等补 `prompt_tokens` / `completion_tokens` / `total_tokens` 三列。

前端在气泡下方渲染一行元信息：时间（今天只显示 `HH:mm`，同年显示 `MM-DD HH:mm`，
更早显示完整日期，悬停看完整时间）+ 用量（`165 tokens`，悬停看「输入 120 · 输出 45」）。
没有用量时只显示时间。

> 原 `DELETE /api/chat/messages`（清空该用户全部对话记录）已下线，调用返回 `404` / `405`；
> 改为逐会话删除。

## 知识库检索增强

发送消息时，后端先用消息内容在考生自己的知识库里检索片段（见 `docs/knowledge-base.md`），
把命中片段作为参考资料拼进 system prompt，再交给模型。流式与非流式接口行为一致。

请求体可带 `use_knowledge`（布尔，默认 `true`）：

```bash
# 本条消息不检索知识库
curl -b cookies.txt -X POST http://localhost:8000/api/chat/messages \
  -H 'Content-Type: application/json' \
  -d '{"content":"现金流量表怎么编制？","conversation_id":3,"use_knowledge":false}'
```

助手消息新增 `citations` 字段，记录这次回答引用了哪些知识库来源；没有引用时为空数组：

```json
{
  "id": 12,
  "role": "assistant",
  "content": "…",
  "generated_by": "llm",
  "citations": [
    {
      "document_id": 3,
      "title": "会计讲义",
      "chunk_index": 0,
      "score": 0.62,
      "section_index": null,
      "section_heading": null
    }
  ],
  "created_at": "…"
}
```

引用来源按文档的分段模式给出两种结构（见 `docs/knowledge-base.md`）：

- **父子分段**：按父段记录，`section_index` 与 `section_heading` 有值，`chunk_index` 与 `score` 为 `null`。
- **其他模式**：按片段记录，`chunk_index` 与 `score` 有值，两个 `section_*` 字段为 `null`。

前端按字段渲染标签，缺字段时回退到片段标签。

行为约定：

- **无命中**：知识库为空、检索没有命中或检索出错时，不注入任何参考资料，回答照常返回，
  `citations` 为空。检索出错只记日志，不会让发送失败。
- **降级**：模型不可用走规则回复时，`citations` 为空——规则回复没有用到片段。
- **中断**：流式回答被客户端中断时，已生成的部分连同 `citations` 一起落库。
- **隔离**：检索与引用来源都按 `user_id` 过滤，不会出现其他用户的文档。

注入内容的规模分两条路径：

- **片段级**（自动 / 自定义模式）：由 `KB_SEARCH_TOP_K`（条数，默认 5）、`KB_SNIPPET_CHARS`
  （单片段字符数，默认 400）与 `KB_CONTEXT_CHARS`（总字符数，默认 2000）三重截断控制。
- **父段级**（父子分段）：命中片段所属父段的全部片段按序拼接后注入，同一父段只注入一次；
  最多注入 3 个父段，单个父段截断到 1200 字符，参考资料总长不超过 3000 字符。
  被截断的父段在参考资料里标注「内容已截断」。

两条路径都按检索相关度顺序追加，装不下的块直接结束列表，不会让更不相关的片段插队。

## 流式发送（SSE）

`POST /api/chat/messages/stream`，`Content-Type: text/event-stream`。语义与上面的非流式接口一致
（同样的校验、限流、上下文、降级），区别只在传输方式。

```bash
curl -b cookies.txt -N -X POST http://localhost:8000/api/chat/messages/stream \
  -H 'Content-Type: application/json' \
  -d '{"content":"今天该优先学什么？","conversation_id":3}'
```

事件顺序：

| 事件 | 次数 | 负载 | 含义 |
|---|---|---|---|
| `meta` | 1 | `{"user_message": {...}}` | 用户消息已落库（带真实 id） |
| `delta` | 0..N | `{"text": "增量内容"}` | 助手回复的增量片段 |
| `done` | 1 | `{"assistant_message": {...}}` | 完整回复已落库（含 `generated_by` 与 token 用量） |
| `error` | 0..1 | `{"detail": "..."}` | 流开始后出错（此时已无法改状态码） |

响应头固定带 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no`。

几个行为约定：

- **中断保留**：客户端断开时，已生成的内容会落库为一条助手消息；一个字都没生成时只保留用户消息，
  不写空消息。
- **中途失败**：已推送部分内容后模型中断，发 `error` 事件并保留已有内容，**不会**在后面拼接规则回复。
- **降级**：模型在流开始前就不可用（未配 key、连接失败），规则回复作为单个 `delta` 推送，
  `generated_by` 标为 `rules`。
- **错误码**：401 / 404 / 422 / 429 在流开始前返回，不产生任何消息记录。

### 反向代理

带缓冲的反代会把事件攒成一次响应，流式退化成「假流式」。nginx 需要：

```nginx
location /api/chat/ {
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 300s;
}
```

### 前端

用 `src/api.ts` 的 `streamSse(path, options, onEvent)`，内部是 `fetch` + `ReadableStream` +
`TextDecoder({ stream: true })`（保证跨 chunk 的多字节字符不丢字）。`EventSource` 不支持 POST 和
自定义头，这里不用它。`signal` 传 `AbortController.signal` 即可中途停止。

前端在流式接口返回 404/405 时自动回退到非流式 `POST /api/chat/messages`。

对话页（`src/pages/ChatPage.tsx`）是双栏：左侧会话列表（新建 / 切换 / 删除），右侧当前会话。
当前会话 ID 同步在 URL 查询参数 `?c=<id>`，刷新后仍在原会话；URL 里的会话不存在时回退到最近一条。
消息缓存按 `['chat','messages', conversationId]` 区分，发送成功后刷新会话列表以更新标题与排序。

## 上下文

每次发送时，后端把以下数据拼成 JSON 注入 system prompt（`app/services/chat.py: build_context`）：

- 今天日期与用户时区
- 考试列表：名称、考试日期、剩余天数、每日可投入时长
- 统计：连续打卡天数、本周/累计学习时长、计划完成率、今日任务数与完成数
- 各科目进度
- 今日任务、逾期任务（各取前若干条）、待办总数
- 掌握度偏低（≤3）的任务

最近 `CHAT_HISTORY_LIMIT`（默认 20）条消息作为多轮上下文回放，**只取当前会话**；
单个会话最多保留 `CHAT_MESSAGE_CAP`（默认 200）条，超出后自动裁掉该会话最旧的。
`CHAT_MESSAGE_CAP` 与 `CHAT_CONVERSATION_CAP` 的下界都是 1——配成 `0` 时裁剪会退化成
「删光该会话全部消息 / 删光全部会话」，启动时会被配置校验拒绝。

## 配置

| 环境变量 | 说明 |
|---|---|
| `LLM_CHAT_MODEL` | 对话用模型 |
| `CHAT_HISTORY_LIMIT` | 回放给模型的历史条数（当前会话内） |
| `CHAT_MESSAGE_CAP` | 单会话消息存储上限，最小 1 |
| `CHAT_CONVERSATION_CAP` | 单用户会话数量上限，默认 50，最小 1 |
| `RATE_LIMIT_CHAT` | 发送与新建会话接口限流，默认 `20/minute` |
| `RATE_LIMIT_DEFAULT` | 删除会话接口限流，默认 `120/minute` |

未配置 `LLM_API_KEY` 或调用失败时不会报错，而是返回基于数据的规则回复
（`fallback_reply`），并在消息上标记 `generated_by = "rules"`。

## 升级与迁移

- 项目没有迁移工具：启动时 `create_all()` 建新表 `chat_conversations`，`ensure_schema()`
  幂等地给 `chat_messages` 补 `conversation_id` 列（SQLite `ADD COLUMN` 不能补外键，引用完整性
  由应用层保证，删除会话时显式先删消息）。
- **补列后无会话归属的旧消息会被丢弃**（升级前的扁平历史无法归入任何会话），日志里记录删除行数。
  升级前请先备份 `app.db`。
- 前后端必须同版本发布：旧前端不带 `conversation_id` 会收到 `422`。

## 数据隔离

`chat_conversations` 与 `chat_messages` 都按 `user_id` 过滤，删除账号时随 `users` 级联删除。

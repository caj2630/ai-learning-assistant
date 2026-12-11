# Design: add-chat-streaming

## Context

现有 `POST /api/chat/messages` 是同步 JSON 接口：`send_message` 里同步调用 `llm.chat()`，拿到完整字符串后一次性 `ChatReplyOut` 返回，前端用 `useMutation` 等结果。

约束：
- 后端 FastAPI 0.162 + 同步 SQLAlchemy Session（`get_db` 是 yield 依赖，请求结束即关闭）。
- LLM 走 httpx 同步 `post`，接口是 OpenAI 兼容格式（DeepSeek 等）。
- 认证走 Cookie（`SameSite=None` 跨站），前端 `fetch` 带 `credentials: 'include'`。
- 已有的降级逻辑 `fallback_reply(context)` 与 `generated_by` 标记必须保持一致。

## Goals / Non-Goals

**Goals**：模型输出逐段到达前端；用户可中途停止；已生成内容不丢；降级、限流、隔离语义与非流式一致。

**Non-Goals**：不引入 WebSocket、不引入新依赖、不改数据库表结构、不做 token 级计费或断点续传。

## Decisions

### 1. 传输方式：SSE over POST，不用 WebSocket

选 `text/event-stream` + POST。理由：只需服务端→客户端单向推送；复用现有 Cookie 认证与 CORS；`fetch` + `ReadableStream` 即可读，`EventSource` 不支持 POST 和自定义 header 但我们不需要它。

WebSocket 需要额外的握手、鉴权与代理配置，收益只有双向通道——本场景用不上。

### 2. 事件协议：三类事件，JSON 负载

```
event: meta    data: {"user_message": {...}}
event: delta   data: {"text": "增量内容"}
event: done    data: {"assistant_message": {...}}
```

- `meta` 先发，携带已落库的用户消息，前端可以立刻渲染用户气泡并拿到真实 id。
- `delta` 可 0..N 次，只含增量文本，前端追加渲染。
- `done` 一次，携带落库后的完整助手消息（含 `generated_by`），前端用它替换增量缓冲并对齐服务端 id。
- 出错在流开始前用 HTTP 状态码（401/422/429）；流开始后无法改状态码，统一发 `event: error` + `{"detail": "..."}` 然后结束。

不用命名事件也可以（只发 `data:` 行靠顺序区分），但显式 `event:` 让前端好做 `addEventListener` 分发，也便于调试。

### 3. 落库时机：用户消息流前提交，助手消息流后提交

`meta` 事件要求用户消息已有真实 id，所以先 `db.add(user_message); db.commit()`。助手消息要等全文生成完才有内容，所以放在 `done` 之前提交。

中途断开时，生成器会收到 `GeneratorExit`/`asyncio.CancelledError`。在 `finally` 里用**新的 Session**（不能复用请求级 `db`，它可能已关闭）把已累积的 `buffer` 落库：`buffer` 非空才写助手消息，否则只留用户消息——对应 spec 的两个中断场景。

### 4. DB 会话：生成器内自建 Session

`get_db` 依赖在响应体发完之后就关闭，而流式生成器在响应体发送期间仍在运行。方案：路由函数签名保留 `db: Depends(get_db)` 用于鉴权、读历史、构建 context、提交用户消息；生成器内部用 `SessionLocal()` 自开会话做助手消息落库，`with` 块保证关闭。

代价是两次会话。收益是不依赖 FastAPI 对流式响应与依赖清理顺序的实现细节（不同版本行为不一致，是常见坑）。

### 5. 线程模型：同步生成器 + `StreamingResponse`

FastAPI 会把同步生成器放到线程池迭代，不阻塞事件循环。LLM 客户端保持 httpx 同步 `client.stream()`，与现有 `_post` 风格一致，无需引入 `AsyncClient`。

代价：占用一个线程池槽位。默认线程池 40，聊天并发远低于此，可接受。

### 6. LLM 适配层：`chat_stream()` 生成器，复用 prompt 组装

`services/llm.py` 把现有 `chat()` 的 prompt 组装抽成 `_chat_messages(history, context)`，`chat()` 与新增的 `chat_stream()` 共用。`chat_stream()` 内部：

```python
with httpx.stream("POST", url, headers=..., json={**payload, "stream": True}, timeout=...) as response:
    response.raise_for_status()
    for line in response.iter_lines():
        if not line.startswith("data: "): continue
        chunk = line[6:].strip()
        if chunk == "[DONE]": break
        delta = json.loads(chunk)["choices"][0]["delta"].get("content")
        if delta: yield delta
```

未配 key 时 `chat_stream()` 直接 `raise LLMError`，由路由在**推送任何 delta 之前**捕获并切换到 `fallback_reply`——这样降级是「一次完整规则回复 + 一个 delta 事件」，符合 spec。

已推送部分内容后模型中断：`httpx` 抛错，路由发 `error` 事件并保留 buffer 落库，**不**追加规则回复（spec 明确）。理由：把规则回复接在模型半截输出后面会得到语义错乱的拼接文本。

### 7. 客户端中断：前端 `AbortController`

前端点「停止生成」时 `controller.abort()`。后端生成器在下次 `yield` 时抛 `GeneratorExit`，走第 3 条的 `finally` 落库。注意 SSE 响应里 `X-Accel-Buffering: no` 与 `Cache-Control: no-cache` 必须带上，否则反向代理会缓冲整段。

### 8. 频率限制与降级语义与非流式一致

流式接口同样挂 `@limiter.limit(CHAT_LIMIT)`。限流在流开始前生效，返回 429，不会出现「已经开始流了才被限流」。

### 9. 前端：不复用 `api()` 封装

`api.ts` 的 `api()` 读完整 JSON，不适合流。新增 `streamSse(path, options, handlers)` 工具：发请求、检查 `response.ok`（非 2xx 时按现有逻辑解析 `detail` 抛 `ApiError`）、然后读 `response.body.getReader()`，用 `TextDecoder` 增量解码并按 `\n\n` 切分事件。

ChatPage 侧用 `useState` 维护「流式中的助手消息」+ `useRef` 存 AbortController，结束后 `setQueryData` 把 `done` 事件里的两条消息写进 react-query 缓存，与现有 `onSuccess` 行为对齐。保留 `useMutation` 用于非流式回退路径（见 Risks）。

## Risks / Trade-offs

- **[反代缓冲导致「假流式」]** → 响应头加 `Cache-Control: no-cache`、`X-Accel-Buffering: no`；部署到带缓冲的 nginx 时需 `proxy_buffering off`。已写进 `docs/chat.md`。
- **[流式响应与依赖清理顺序在 FastAPI 各版本不一致]** → 生成器内自建 Session，不依赖请求级 `db` 存活。
- **[线程池占用]** → 同步生成器占用一个线程；聊天并发低，可接受。若日后成为瓶颈再换 `AsyncClient` + `async def`。
- **[前端 SSE 解析写错导致丢字]** → 用 `TextDecoder({ stream: true })` 处理跨 chunk 的多字节字符；解析逻辑抽成独立函数并单测覆盖。
- **[不兼容旧浏览器]** → `ReadableStream` + `fetch` 在目标浏览器（近 3 年）全部支持，不做 polyfill。
- **[测试环境无法真流式]** → 用 `TestClient` 的 `client.stream("POST", ...)` 读完整事件序列断言；FakeLLM 提供 `chat_stream()` 生成器。

## Migration Plan

1. 后端先上：新增接口与 `chat_stream()`，不动旧接口 → 前端未发布时行为不变。
2. 前端切换到流式接口；旧接口保留，非流式作为降级回退路径（前端在流式接口返回 404/405 时自动改用旧接口）。
3. 回滚：前端改回调用 `POST /api/chat/messages` 即可，后端无需回滚。

## Open Questions

无。事件协议与中断语义已在 spec 中固定，实现细节（是否拆辅助函数、buffer 用 list 还是 str）不影响外部行为。

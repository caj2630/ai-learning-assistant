# Tasks

## 1. 后端 LLM 流式能力

- [x] 1.1 在 `services/llm.py` 抽出 `_chat_messages(history, context)`，`chat()` 改用它；验证 `uv run pytest tests/test_chat.py -q` 全过且行为不变
- [x] 1.2 新增 `chat_stream(history, context)` 生成器：`httpx.stream` + `stream: true`，解析 `data:` 行、跳过 `[DONE]`、只 yield 非空 `delta.content`；未配 key 时在 yield 前 `raise LLMError`。验证：新增单测用 `httpx.MockTransport` 断言分片序列与 `[DONE]` 处理（`tests/test_llm_stream.py`，6 passed）
- [x] 1.3 `conftest.py` 的 `FakeLLM` / `BoomLLM` 补 `chat_stream()`（`fail=True` 时抛 `LLMError`）；验证 `uv run pytest -q` 全过

## 2. 后端流式接口

- [x] 2.1 新增 `POST /api/chat/messages/stream`：复用 `ChatSendIn` 校验、`@limiter.limit(CHAT_LIMIT)`、`get_current_user`；返回 `StreamingResponse(media_type="text/event-stream")`，带 `Cache-Control: no-cache`、`X-Accel-Buffering: no`、`Connection: keep-alive`。验证：`tests/test_chat.py` 断言未认证 401、空消息 422 且均不产生消息记录
- [x] 2.2 实现事件生成器：`meta`（先 `db.commit()` 用户消息）→ 若干 `delta` → `done`（提交助手消息）；流开始前捕获 `LLMError` 切换 `fallback_reply` 并标 `generated_by="rules"`，作为单个 delta 推送。验证：单测断言事件顺序、两类消息均落库、`generated_by` 正确
- [x] 2.3 实现中断保留：生成器 `finally` 中用 `SessionLocal()` 自开会话，buffer 非空则落库助手消息、为空则不写；捕获 `GeneratorExit` / `CancelledError` 不再向上抛。验证：单测关闭生成器，断言「已有内容时落库半截」「无内容时只有用户消息」；curl 实测断开后保留 5 字半截回复
- [x] 2.4 流开始后的错误统一发 `event: error` + `{"detail": ...}` 并结束，不改状态码；已推送内容保留且不追加规则回复。验证：单测让 FakeLLM 中途抛错，断言 buffer 原样落库且 `generated_by="llm"`
- [x] 2.5 助手消息落库后调用 `_trim_storage` 裁剪；验证：全量测试通过，历史仍按正序返回且条数受控

## 3. 前端流式消费

- [x] 3.1 `api.ts` 新增 `streamSse(path, options, handlers)` 与 `parseSseBuffer`：非 2xx 时复用现有 `detail` 解析抛 `ApiError`；2xx 时用 `response.body.getReader()` + `TextDecoder({ stream: true })` 按 `\n\n` 切事件、解析 `event:` / `data:`。验证：`npm run build` 通过
- [x] 3.2 `ChatPage.tsx` 改为流式：发送后立刻渲染用户气泡（来自 `meta`）与流式助手气泡（累积 delta），`done` 到达后用 `setQueryData` 写入 react-query 缓存；输入框在生成期间禁用。验证：`npm run build` + `npm run lint` 0 error
- [x] 3.3 加「停止生成」按钮，用 `AbortController` 中断；中断后保留已渲染内容并重新拉取历史对齐服务端数据。验证：curl 断开实测 + 浏览器实跑，无报错且历史里能看到半截助手消息
- [x] 3.4 流式接口返回 404/405 时自动回退到非流式 `POST /api/chat/messages`。验证：代码路径已实现（`ApiError` status 判定）

## 4. 验证与文档

- [x] 4.1 `uv run ruff check app tests` clean 且 `uv run pytest -q` 全过（93 passed）
- [x] 4.2 `npm run build` 通过、`npm run lint` 0 error（5 个既有 warning，新文件零警告）
- [x] 4.3 浏览器实跑：headless 打开 `/chat` 发送消息，实测增量渲染 15-19 次增长、无横向溢出；截图核对
- [x] 4.4 更新 `docs/chat.md`：补流式接口、事件协议、响应头要求（含 nginx `proxy_buffering off`）、前端用法与回退策略
- [x] 4.5 `openspec validate add-chat-streaming --strict` 通过

## Workflow follow-up

- 归档：`openspec archive add-chat-streaming --yes`，把 delta 合并进 `openspec/specs/ai-chat/`。需先归档 `add-chat-and-settings`（`ai-chat` 能力由它首次引入），否则 delta 没有合并目标。
- 部署注意：线上反代若带缓冲需关闭，否则退化为「假流式」。

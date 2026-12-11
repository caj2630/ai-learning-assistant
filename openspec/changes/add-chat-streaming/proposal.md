# Change: add-chat-streaming

## Why

当前 AI 对话是一次性返回整条回复。模型生成一段 300 字建议通常要 5-15 秒，这期间界面只有一个静态的「正在思考…」气泡，用户无法判断是在等待还是已经卡死，也无法在看到开头发现问错时及时中断。改成流式输出可以立刻看到回答开始、感知生成进度，并支持中途停止。

## What Changes

- 新增 `POST /api/chat/messages/stream`，以 `text/event-stream` 逐段推送助手回复；用户消息在流开始前即落库，助手消息在流结束时落库。
- LLM 适配层新增流式方法，对接 OpenAI 兼容接口的 `stream: true` 增量响应。
- 客户端中途断开时保留已生成的内容并落库，不产生半截丢失的记录。
- 前端对话页改为增量渲染：发送后立即显示用户气泡与正在生成的助手气泡，回答逐段追加，支持「停止生成」。
- 保留现有非流式 `POST /api/chat/messages`，作为兼容入口与降级路径。
- 模型不可用时的规则降级在流式路径上同样生效。

不做：语音/图片输入、多模态输出、对话内写操作（改计划、记打卡）、把流式内容落库为多条消息。

## Capabilities

- **Modified Capabilities**: `ai-chat` — 新增流式回复能力，并明确降级、中断、频率限制在流式路径上的行为。

## Impact

- 后端：`app/services/llm.py`（流式调用）、`app/routers/chat.py`（新接口与事件协议）、`app/config.py`（流式相关开关）、`app/schemas.py`（如需）。
- 前端：`src/pages/ChatPage.tsx`（增量渲染与中断）、`src/api.ts`（SSE 读取工具）、`src/types.ts`。
- 测试：`tests/test_chat.py` 补流式用例，`tests/conftest.py` 的 FakeLLM 补流式方法。
- 文档：`docs/chat.md` 补流式协议与前端用法。
- 依赖：不新增依赖（httpx 已支持流式读取，前端用原生 `fetch` + `ReadableStream`）。

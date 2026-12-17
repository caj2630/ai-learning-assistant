# Tasks

## 1. 后端：新建会话改为幂等复用

- [x] 1.1 `app/routers/chat.py` 新增 helper `_latest_empty_conversation(db, user_id) -> ChatConversation | None`：用 `NOT EXISTS (SELECT 1 FROM chat_messages WHERE conversation_id = chat_conversations.id)` 找出该用户**不含任何消息**的会话，按 `updated_at DESC, id DESC` 取第一个；**判据不得使用 `title == CONVERSATION_TITLE_DEFAULT`**。验证：单测造「有消息但标题仍是『新对话』」的会话，断言它不会被返回
- [x] 1.2 `create_conversation` 改为先查空会话：有则复用（不新建、不改 `created_at`/`updated_at`），把 `response.status_code` 改为 `200`；无则保持原创建逻辑并返回 `201`；函数签名注入 `response: Response`，`response_model` 与路由装饰器的 `status_code=201` 保持不变。验证：单测断言首次创建 201、二次调用返回同一 id 且 200、返回体的 `created_at` 未变
- [x] 1.3 复用分支清理其余空会话，用**单条原子语句**：`DELETE FROM chat_conversations WHERE user_id = :uid AND id != :reused_id AND NOT EXISTS (SELECT 1 FROM chat_messages WHERE chat_messages.conversation_id = chat_conversations.id)`，判据与删除在同一条语句内求值；**不得预查 id 列表、不得单独执行 `DELETE FROM chat_messages`**（实测「先查 id 再显式删消息」会把并发提交的真实消息删掉），清理行数写日志。验证：单测断言清理后该用户只剩一个空会话、被清理会话的历史查询返回 404、含消息的会话与消息完全不受影响；另加一条并发用例——在判据求值与删除之间提交一条消息，断言该会话与消息都幸存
- [x] 1.4 `_trim_conversations` **只在创建分支调用**，复用分支不得触发会话上限裁剪。验证：单测把会话数造到上限、且存在一个空会话，点新建后断言复用了该空会话且没有任何有内容的会话被裁掉
- [x] 1.5 限流与事务：`@limiter.limit(CHAT_LIMIT)` 保持不变（复用与创建都受限）；复用 + 清理在同一个事务内一次 `commit()`，中途失败整体回滚。验证：单测断言连续请求触发 429 时不产生任何会话变更；`uv run ruff check app` clean
- [x] 1.6 `app/config.py` 给 `chat_message_cap` 加 `ge=1` 下界校验（`Field(ge=1)` 或等价校验）：配成 `0` 时 `_trim_storage` 会执行 `DELETE ... WHERE id NOT IN ()`，SQLAlchemy 把空 `NOT IN` 渲染成永真条件、把该会话消息全部删光（实测确认），会话随即变成空会话并被本变更的清理删掉。验证：单测断言 `chat_message_cap=0` 在配置加载时被拒绝

## 2. 后端测试

- [x] 2.1 `tests/test_chat.py` 新增「幂等新建」用例组：连续调用 `POST /api/chat/conversations` 三次，断言会话数只增加 1、返回 id 相同、状态码依次为 201/200/200。验证：`uv run pytest tests/test_chat.py -q` 全过
- [x] 2.2 补「多个空会话时复用最近活跃的并清理其余」：造 3 个空会话，调用新建后断言返回的是最近创建的那个、另外两个已消失（列表不含、历史 404）。验证：同上
- [x] 2.3 补「含消息的会话绝不被清理」：造 2 个有消息的会话 + 2 个空会话，调用新建后断言有消息会话的 id、标题、消息条数与内容完全不变。验证：同上
- [x] 2.4 补「空会话发消息后不再被复用/清理」：在一个空会话里发一条消息后调用新建，断言该会话保留且系统另建了一个新的空会话。验证：同上
- [x] 2.5 补「判据不看标题」：造一个含消息但标题仍为「新对话」的会话（首条消息规整后为空），断言它既不被复用也不被清理。验证：同上
- [x] 2.6 补「未认证仍 401 且不创建/不清理」与「跨用户互不影响」：用户 B 的空会话不会被用户 A 的新建请求清理。验证：同上
- [x] 2.7 既有断言 `POST /api/chat/conversations` 返回 201 的用例按「首次创建 201、复用 200」调整；`tests/utils.py` 若有 `create_conversation` helper，改为容忍 200 并返回会话体。验证：`uv run pytest -q` 全过（`test_backup_script` 的沙箱 tmp 报错为既有问题，与本变更无关）

## 3. 前端

- [x] 3.1 `src/pages/ChatPage.tsx` 的 `createMutation.onSuccess` 改为：`selectConversation(created.id)` 后 `invalidateQueries(['chat','conversations'])`，并 `removeQueries({ queryKey: ['chat','messages'] })` 清掉已被清理会话的消息缓存（`deleteMutation` 已有同类处理，`createMutation` 缺）；**不再**只 `setQueryData` 前插（被清理掉的空会话若留在缓存里会点出 404）。按钮与 `send()` 里的自动建会话调用方式保持不变。验证：`npm run build` 通过、`npm run lint` 0 error
- [x] 3.2 前端不新增本地去重逻辑（不在点击前判断「列表里已有空会话」），收敛只依赖服务端幂等。验证：代码走查确认 `createMutation` 的 `mutationFn` 未改动
- [x] 3.3 确认「存量空会话只在调用新建接口时收敛」这一边界可接受并在验收里体现：不点新建、直接在自动选中的会话里发消息，列表中的存量空会话保持不变。验证：浏览器实跑时记录该现象，不视为缺陷

## 4. 文档

- [x] 4.1 更新 `docs/chat.md`：`POST /api/chat/conversations` 的幂等语义（复用 200 / 创建 201）、空会话判据为「不含任何消息」而非标题、复用时清理其余空会话、复用不触发会话上限裁剪、清理只在新建接口触发（列表与发送接口不清理）、`CHAT_MESSAGE_CAP` 的下界为 1。验证：文档中的 curl 示例按原样可执行，示例需覆盖「连续两次新建只多一个会话」

## 5. 集成验证

- [x] 5.1 起后端冒烟：连续 `POST /api/chat/conversations` 三次（核对 201/200/200 与 id 相同）→ 列表只有一个空会话 → 在该会话发消息后再新建 → 得到新的空会话且旧会话消息完好 → 手动造两个空会话后调用新建 → 只剩一个。验证：curl 逐条执行并核对响应与列表内容
- [x] 5.2 浏览器实跑 `/chat`：连点「新建对话」三次，列表不增长且当前会话不变；删掉唯一的空会话后再点新建能正常创建。验证：截图核对，无控制台报错

## Workflow follow-up

- **归档顺序**：必须先归档 `add-chat-conversations`（`openspec archive add-chat-conversations --yes`，把 `chat-conversations` 建进 `openspec/specs/`），再执行 `openspec validate reuse-empty-chat-conversation --strict` 与 `openspec archive reuse-empty-chat-conversation --yes`——本变更的 delta 目标 `chat-conversations` 在归档前不存在于主 spec。
- **提交**：`add-chat-conversations` 的代码已入库（commit `2c56d67`），本次改动是独立的 6 个文件，可单独成一个 commit。
- **发布注意**：前端若未同步更新，行为仍正确，只是列表里会短暂残留被清理的会话条目，刷新页面即恢复。

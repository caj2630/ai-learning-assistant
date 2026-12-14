# Change: add-knowledge-base-rag

## Why

AI 对话目前只能看到结构化学习数据（考试、计划、打卡、掌握度），考生自己手头的资料——讲义、笔记、错题整理、教材章节——完全进不了对话。问「这道题涉及的知识点我笔记里怎么记的」时，助手只能回答「数据里没有」。知识库 + 检索增强（RAG）让助手能引用考生自己的资料作答，并把依据摊开给考生看，回答从「泛泛建议」变成「有出处可核对」。

## What Changes

- 新增知识库：考生可上传文件（`.md` / `.txt` / `.pdf` / `.docx`）或直接粘贴文本，系统提取正文、按段落切块并建立全文检索索引。
- 新增检索接口：按关键词全文检索（SQLite FTS5 + trigram 分词，零新增检索依赖、免 embedding 密钥），返回相关片段、所属文档与相关度排序。
- 新增知识库页面 `/knowledge`：文档列表、上传与粘贴入口、文档详情（分块预览）、检索测试面板。
- AI 对话（流式与非流式）新增检索增强：发送消息时先检索知识库，把命中片段作为参考资料注入提示词；无命中或检索失败时按原有路径回答，不影响可用性。
- 助手消息新增引用来源：记录本次回答引用了哪些文档的哪些片段，历史与前端均可查看；考生可按消息关闭「引用知识库」。
- 侧边栏新增「知识库」导航项；窄屏顶部导航同步增加。
- 新增配额：单文件大小、单文档字符数、单用户文档数与总分块数上限，超出拒绝。

不做：向量检索 / embedding、跨用户共享知识库、文档在线编辑、文件夹与标签层级、OCR 扫描件识别、引用片段的点击跳转定位到原文高亮、对话内直接上传文件。

## Capabilities

### New Capabilities

- `knowledge-base`: 考生个人知识库的文档导入（上传与粘贴）、分块与全文索引、文档管理（列表/详情/删除）、关键词检索与配额隔离。

### Modified Capabilities

- `ai-chat`: 新增「检索增强回答」「引用来源可见」「按消息关闭知识库引用」三项要求；流式与非流式路径行为一致。
- `app-shell`: 「导航项与路由映射」增加「知识库」→ `/knowledge`。

## Impact

- 后端：新增 `app/models.py`（`KnowledgeDocument` / `KnowledgeChunk`）、`app/services/knowledge.py`（解析、分块、索引、检索）、`app/routers/knowledge.py`（导入/列表/详情/删除/检索）、`app/services/llm.py`（提示词注入参考资料）、`app/routers/chat.py`（检索增强与引用落库）、`app/schemas.py`、`app/config.py`（配额与开关）、`app/main.py`（注册路由与 FTS5 虚表初始化）。
- 数据库：`knowledge_documents` / `knowledge_chunks` 两张表 + 一张 FTS5 虚拟表；`chat_messages` 增加 `citations` JSON 列。SQLite 需 ≥ 3.34（当前环境 3.51.0，已实测 trigram 可用）。
- 前端：新增 `src/pages/KnowledgePage.tsx` 与知识库组件；`src/components/Sidebar.tsx` 加导航项；`src/pages/ChatPage.tsx` 展示引用来源与知识库开关；`src/types.ts`、`src/api.ts`、`src/App.tsx`。
- 依赖：新增 `pypdf`（PDF 正文提取）与 `python-docx`（DOCX 正文提取）；检索本身不新增依赖。
- 测试：新增 `tests/test_knowledge.py`；`tests/test_chat.py` 补检索增强与引用用例。
- 文档：新增 `docs/knowledge-base.md`；`docs/chat.md` 补检索增强与引用字段。
- 归档顺序：本 change 的 `ai-chat` 与 `app-shell` delta 依赖 `add-chat-and-settings` 先归档（两者都改 `app-shell` 的同一 requirement），需按 `add-chat-and-settings` → `add-chat-streaming` → `add-knowledge-base-rag` 顺序归档。

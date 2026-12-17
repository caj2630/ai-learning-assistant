# 知识库（knowledge-base）

考生把自己的讲义、笔记、错题整理导入知识库，系统提取正文、切块并建立关键词全文索引，
供 AI 对话检索引用（对话侧行为见 `docs/chat.md`）。

## 接口

```bash
# 上传文件（.md / .txt / .pdf / .docx），multipart 字段名 file
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents \
  -F 'file=@会计讲义.md'

# 上传时指定分段模式与档位
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents \
  -F 'file=@会计讲义.md' -F 'chunk_mode=parent-child' -F 'chunk_preset=coarse'

# 粘贴文本
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents/text \
  -H 'Content-Type: application/json' \
  -d '{"title":"错题整理","content":"第 1 题：借贷记账法的记账规则。"}'

# 粘贴时指定分段模式
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents/text \
  -H 'Content-Type: application/json' \
  -d '{"title":"讲义","content":"## 第一章\n\n正文。","chunk_mode":"parent-child"}'

# 文档列表（创建时间倒序）
curl -b cookies.txt http://localhost:8000/api/knowledge/documents

# 文档详情 + 分块预览（chunk_limit 默认 50，上限 200）
curl -b cookies.txt 'http://localhost:8000/api/knowledge/documents/1?chunk_limit=20'

# 删除文档（连同分块与索引）
curl -b cookies.txt -X DELETE http://localhost:8000/api/knowledge/documents/1

# 检索
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"现金流量表怎么编制","top_k":5}'
```

检索返回：

```json
{
  "query": "现金流量表怎么编制",
  "hits": [
    {
      "chunk_id": 12,
      "document_id": 3,
      "title": "会计讲义",
      "chunk_index": 0,
      "content": "【会计讲义】\n现金流量表的编制方法包括直接法和间接法。",
      "score": 0.62,
      "section_index": null,
      "section_heading": null
    }
  ]
}
```

`document_ids` 可选，用于把检索限定在某几篇文档内；`top_k` 默认 5，范围 1–20，越界返回 422。
父子分段文档的命中额外带 `section_index` 与 `section_heading`，其他模式这两个字段为 `null`。

### 分段模式与档位

| `chunk_mode` | 含义 | `chunk_preset` |
|---|---|---|
| `auto`（默认） | 按空行聚合的自动分块，行为与本能力引入前完全一致 | 忽略 |
| `parent-child` | 按 `#`~`###` 标题划分父段，父段内再切片段 | 可选，默认 `standard` |
| `custom` | 整篇按档位切分，不划分父段 | 必填 |

| 档位 | 目标 | 单片段上限 | 重叠 |
|---|---|---|---|
| `fine` | 250 | 400 | 60 |
| `standard` | 400 | 600 | 80 |
| `coarse` | 800 | 1200 | 120 |

模式或档位取值非法时返回 422，且不创建任何文档或片段。

父段规则：每个 `#`~`###` 标题行开启一个父段，父段内容为该标题之后、下一个标题之前的全部正文；
标题行本身不进入片段正文。只有标题没有正文的标题不生成父段；第一个标题之前的正文归入标题为空的父段。
文档不含任何标题（或所有标题都没有正文）时按每 1200 字符一个父段划分。PDF / DOCX 提取出的正文
通常没有标题层级，父子模式会退化为固定窗口。

文档概要（列表与详情）返回 `chunk_mode`、`chunk_preset`、`revision`（修订号）与 `has_manual_edits`。
父子模式下详情额外返回 `sections`，按父段分组：

```json
{
  "id": 3,
  "chunk_mode": "parent-child",
  "revision": 1,
  "has_manual_edits": false,
  "sections": [
    {
      "section_index": 0,
      "section_heading": "第一章 资产负债表",
      "chunks": [{"id": 12, "chunk_index": 0, "content": "…", "char_count": 380}]
    }
  ]
}
```

父段正文不单独存表，由同一 `section_index` 的片段按 `chunk_index` 顺序拼接派生，
因此手动编辑片段后父段自动保持一致。

### 片段编辑与重新分段

四个写操作都要求请求体携带文档当前的 `revision`，不匹配返回 409；成功后修订号加一。
他人文档一律 404。

```bash
# 编辑片段正文（正文不含「【标题】」前缀，服务端按当前父段标题重写）
curl -b cookies.txt -X PATCH http://localhost:8000/api/knowledge/documents/3/chunks/0 \
  -H 'Content-Type: application/json' \
  -d '{"content":"改过的正文。","revision":1}'

# 按正文内字符位置拆成两个片段
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents/3/chunks/0/split \
  -H 'Content-Type: application/json' \
  -d '{"position":120,"revision":2}'

# 合并同一父段内相邻的两个片段
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents/3/chunks/merge \
  -H 'Content-Type: application/json' \
  -d '{"left_index":0,"right_index":1,"revision":3}'

# 重新分段
curl -b cookies.txt -X POST http://localhost:8000/api/knowledge/documents/3/rechunk \
  -H 'Content-Type: application/json' \
  -d '{"chunk_mode":"parent-child","chunk_preset":"coarse","revision":4}'
```

| 操作 | 约束 | 失败 |
|---|---|---|
| 编辑 | 正文 1–1200 字符 | 空或超长 422 |
| 拆分 | 位置需在 1 到「正文长度-1」之间；拆分后两段都不能为空 | 越界 422；分块配额不足 409 |
| 合并 | 必须相邻（`right_index = left_index + 1`）且属于同一父段 | 不相邻 422；跨父段 409 |
| 重新分段 | 含手动编辑时必须带 `confirm_discard_edits: true` | 未确认 409 |

每个操作都在同一事务内改片段行、重建该文档的索引、修订号加一；失败整体回滚，索引与片段不会漂移。
编辑、拆分、合并成功后 `has_manual_edits` 置为 `true`，重新分段成功后置为 `false`。
重新分段的输入是「现有片段正文去前缀后按序拼接」，所以手动编辑过的内容会进入新分段。

### 状态码

| 状态 | 含义 |
|---|---|
| 401 | 未登录 |
| 404 | 文档不存在，或不属于当前用户（不区分两者，避免泄露存在性） |
| 409 | 文档数或分块数配额已满；修订号过期；跨父段合并；重新分段未确认丢弃手动编辑 |
| 413 | 文件大小或单文档字符数超限 |
| 415 | 文件扩展名不在支持列表内 |
| 422 | 正文为空、提取不出文本、查询为空、`top_k` 越界、分段模式或档位非法、片段正文越界、拆分位置越界、合并不相邻 |

失败请求不会产生任何文档或分块。

## 存储与索引

- 只保存提取出的正文，**原文件不落盘**，因此没有路径穿越与磁盘占用问题；文件名仅作为展示标题
  （去掉目录、控制字符，截断到 200 字符）。
- 分块：按空行切段后聚合，`standard` 档目标 400 字符、硬上限 600 字符、相邻块重叠 80 字符；
  每块前缀「文档标题 › 章节标题」，命中结果与引用展示都带上下文。父子模式下章节标题取父段标题。
- 索引：SQLite FTS5 虚拟表 `knowledge_chunks_fts`，`tokenize='trigram'`，行号即分块 id，
  由服务层在同一事务里写入与删除。
- 启动时 `ensure_schema()` 幂等执行：建虚拟表、补 `chat_messages.citations` 列、
  给 `chat_messages` 补 `conversation_id` 列并丢弃无会话归属的旧消息、
  给 `chat_messages` 补 `prompt_tokens` / `completion_tokens` / `total_tokens` 三列（旧行保持 NULL）、
  给 `knowledge_documents` 补 `chunk_mode` / `chunk_preset` / `revision` / `has_manual_edits`、
  给 `knowledge_chunks` 补 `section_index` / `section_heading`、探测 FTS5 能力。
  既有文档升级后默认 `auto`、修订号为 1，不会被重新分段。

### 检索与降级

查询先去掉 FTS 语法字符、按标点切成子句，再把每个子句展开成 3 字符滑窗（上限 24 个短语），
以 OR 短语查 FTS5，用 `bm25()` 排序，对外得分 `1 / (1 + |bm25|)`。展开滑窗是为了让
「现金流量表怎么编制」能命中「现金流量表的编制方法」这类非逐字匹配。

以下情况退回 `LIKE` 关键词模糊匹配（按命中短语数与出现次数排序），接口仍返回 200：

- 所有查询短语长度都小于 3（trigram 索引无法匹配，实测 `MATCH '"英语"'` 返回空）；
- FTS5 不可用（启动时探测失败）；
- FTS 检索抛错。

用户与文档过滤始终下推到 SQL，不在应用层先捞全表再筛。

## 配额与配置

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `KB_MAX_FILE_BYTES` | 5242880 | 单文件大小上限，超限 413（流式累计，不整块读入内存） |
| `KB_MAX_DOC_CHARS` | 200000 | 单文档字符数上限，超限 413 |
| `KB_MAX_DOCUMENTS_PER_USER` | 50 | 单用户文档数，超限 409 |
| `KB_MAX_CHUNKS_PER_USER` | 5000 | 单用户总分块数，超限 409 |
| `KB_SEARCH_TOP_K` | 5 | 检索默认返回条数 |
| `KB_SEARCH_TOP_K_MAX` | 20 | 检索返回条数上限 |
| `KB_CONTEXT_CHARS` | 2000 | 注入对话提示词的参考资料总字符数 |
| `KB_SNIPPET_CHARS` | 400 | 注入时单片段字符数 |
| `RATE_LIMIT_KB_UPLOAD` | 10/minute | 导入接口限流 |
| `RATE_LIMIT_KB_SEARCH` | 60/minute | 检索接口限流 |

依赖：`pypdf`（PDF 正文）、`python-docx`（DOCX 段落与表格）、`python-multipart`（上传解析）。
检索本身不新增依赖，也不需要 embedding 密钥。

## 运维

```bash
# 索引与分块不一致时全量重建
cd backend && uv run python -m app.cli kb-reindex
```

SQLite 需 ≥ 3.34（trigram 分词）。扫描件 PDF 提不出文字时返回 422「未提取到文本内容」，
不做 OCR。

## 数据隔离

`knowledge_documents` 与 `knowledge_chunks` 都按 `user_id` 过滤，检索 SQL 同样带 `user_id` 条件；
删除账号时随 `users` 级联删除。跨用户访问一律 404。

## 前端

`/knowledge` 页面：左列文档列表，右侧「文档详情 / 检索测试」两个标签页。

- **导入区**：上传与粘贴共用一套「分段方式 + 分块档位」选择器；自动分段时档位禁用。
  上传支持拖拽与键盘触发。
- **文档详情**：左侧是父段树（父子分段）或片段列表（其他模式），父段行可折叠并显示片段数与字符数；
  右侧是片段编辑区，可改正文、在光标处拆分、与下一片段合并。每次写操作成功后修订号加一，
  过期请求返回 409 并在编辑区的错误条里展示。
- **重新分段**：详情页右上角入口，弹出对话框选择新的模式与档位；文档含手动编辑时对话框会提示将丢弃编辑。
- **检索测试**：结果高亮命中词，父段命中的标签显示「文档 › 章节」，点击跳到对应片段。

深链：`/knowledge?doc=<id>&chunk=<n>` 定位到片段，`/knowledge?doc=<id>&section=<n>` 高亮父段。
对话页的引用来源标签按模式跳到对应深链。

布局：≥1024px 两栏（父段树 + 编辑区），<1024px 单列、树在上编辑区在下；
编辑区操作按钮随内容流排列，不做吸底，避免遮挡正在编辑的正文。

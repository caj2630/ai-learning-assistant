# Design

## Context

当前分块实现见 `backend/app/services/knowledge.py`：`chunk_text(title, text_value)` 按空行切段、贪心聚合到 `CHUNK_TARGET=400` / `CHUNK_MAX=600` / `CHUNK_OVERLAP=80`，每块加「文档标题 › 章节」前缀；片段行与 FTS5 trigram 索引在同一事务内维护，检索只索引片段正文。`add-knowledge-base-rag` 已实现并通过校验但尚未归档，`knowledge-base` 与 `ai-chat` 能力仍以 delta 形式存在于该 change 中。动机见 `proposal.md` 的 Why。

约束：

- 不引入新依赖，不引入向量检索，索引仍是 SQLite FTS5 trigram。
- 无 Alembic，迁移只能靠启动时 `ensure_schema()` 幂等加列。
- 未提供模式参数时行为必须与现状一致，既有文档不能被迫重新分段。

## Goals / Non-Goals

**Goals:**

- 分段模式与档位成为文档级属性，可导入时选择、导入后重新分段。
- 父子结构让检索命中片段、注入与引用用父段，解决答案被块边界切断的问题。
- 片段可手动编辑、拆分、合并，索引与片段始终一致。
- 所有写操作有修订号保护，避免并发覆盖。

**Non-Goals:**

- 片段版本历史与撤销。
- 跨文档合并片段、跨父段合并片段。
- 手动编辑父段（父段内容由片段派生，见决策 2）。
- 按语义或向量自动分块。
- PDF / DOCX 的结构化父段：这两类文档提取出的正文没有可靠的标题层级，父子模式按固定 1200 字符窗口退化。

## Decisions

### 1. 分段参数用显式常量表，不接受任意数值

```python
CHUNK_PRESETS = {
    "fine":     {"target": 250, "max": 400,  "overlap": 60},
    "standard": {"target": 400, "max": 600,  "overlap": 80},
    "coarse":   {"target": 800, "max": 1200, "overlap": 120},
}
AUTO_PRESET = "standard"
SECTION_WINDOW = 1200        # 无标题文档的父段窗口
SECTION_MAX_CHARS = 1200     # 注入时单父段截断
PARENT_INJECT_MAX = 3        # 注入父段数上限
REFERENCE_MAX_CHARS = 3000   # 父子模式参考资料总长
```

接口只接受三档预设名，不接受自定义数字：任意数值会让分块结果不可预测，也让测试无法穷举边界。备选方案「开放数值区间」被放弃。

### 2. 父段内容不单独存储，由片段派生

`knowledge_chunks` 增加 `section_index`（整数，可空）与 `section_heading`（字符串，可空）。父段的完整内容 = 该文档下 `section_index` 相同的全部片段正文按 `chunk_index` 顺序拼接。注入时用一次 `WHERE document_id = ? AND section_index IN (...)` 取出后拼装。

备选方案是新增 `knowledge_sections` 表单独存父段正文，被放弃：手动编辑片段后父段会与片段不一致，需要双写与一致性校验；派生方案下编辑片段即自动更新父段。

### 3. 文档级元数据

`knowledge_documents` 增加四列：`chunk_mode`（`auto` / `parent-child` / `custom`，默认 `auto`）、`chunk_preset`（可空）、`revision`（整数，默认 1）、`has_manual_edits`（布尔，默认 false）。不新增表，`ensure_schema()` 用 `PRAGMA table_info` 检查后 `ALTER TABLE ADD COLUMN`，既有行取默认值。

### 4. 父段边界规则

扫描正文中的 Markdown 标题行（正则 `^#{1,3}\s+`，层级 1 到 3）。每个标题行开启一个新父段，父段内容为该标题行之后、直到下一个标题行之前的全部正文；标题行本身不进入片段正文，父段标题单独存 `section_heading`（截断到 60 字符，与现有 `HEADING_MAX` 一致）。只有标题行而没有正文的标题不生成父段。第一个标题之前的正文归入一个标题为空的父段，保证不丢正文。

文档中没有任何标题（或所有标题都没有正文）时按每 1200 字符一个父段划分，父段标题为空。

备选方案「父段到下一个同级或更高级标题为止」被放弃：实测中它会让文档唯一的一级标题吞掉其下全部二级章节，整篇文档只剩一个父段，父子结构失去意义。

层级只认 1 到 3：四级及以下标题在实际讲义中多为段内小标题，切成父段会让父段过碎。

### 5. 片段正文与前缀分离

片段落库时 `content` 仍带「【文档标题 › 章节】」前缀（检索索引与展示沿用现状），但编辑接口提交的 `content` 视为**正文**，服务端按当前父段标题重写前缀后落库。拆分位置同样相对正文计算，前端在正文文本框里用光标位置。

备选方案「让用户直接改带前缀的全文」被放弃：前缀是服务端生成的定位信息，用户误改会破坏引用展示与父子归属。

### 6. 写操作接口与事务

| 方法 | 路径 | 请求体 |
|---|---|---|
| PATCH | `/api/knowledge/documents/{id}/chunks/{chunk_index}` | `{content, revision}` |
| POST | `/api/knowledge/documents/{id}/chunks/{chunk_index}/split` | `{position, revision}` |
| POST | `/api/knowledge/documents/{id}/chunks/merge` | `{left_index, right_index, revision}` |
| POST | `/api/knowledge/documents/{id}/rechunk` | `{chunk_mode, chunk_preset?, confirm_discard_edits?, revision}` |

每个接口在一个事务内完成：校验归属与修订号 → 改片段行 → `_unindex_document()` + `_index_chunks()` 重建该文档索引 → `revision + 1` → 提交。索引重建范围限定为该文档，不做全量重建。失败时整体回滚，索引与片段不会漂移。

他人资源一律 404，与现有知识库接口一致。

### 7. 修订号与手动编辑标记

修订号是文档级整数，每次成功的写操作加一；请求体必须携带当前修订号，不匹配返回 409。前端在编辑期间持有修订号，保存成功后用响应里的新值覆盖。

任一编辑、拆分、合并成功后 `has_manual_edits = true`；重新分段成功后置为 false。重新分段请求在 `has_manual_edits = true` 且未带 `confirm_discard_edits=true` 时返回 409，响应里说明会丢弃手动编辑。

### 8. 配额校验前移

拆分会让片段数加一。拆分前先计算该考生当前总分块数，超过 `KB_MAX_CHUNKS_PER_USER` 时返回 409 并说明超出的配额项，不改动任何数据。合并不减少配额占用之外的东西，不做额外校验。

### 9. 检索与注入

检索 SQL 不变，仍然只匹配片段正文；命中结果附带 `section_index` 与 `section_heading`。注入阶段分两条路径：

- 父子模式：按 `section_index` 去重，取相关度最高的 3 个父段，每个父段以「章节标题 + 换行 + 该父段全部片段正文按序拼接」拼装后截断到 1200 字符，总长不超过 3000 字符；被截断的父段在参考资料里标注「内容已截断」。
- 其他模式：保持现状，每条片段 400 字符、最多 5 条、总长 2000 字符。

引用来源 JSON 在父子模式下存 `{document_id, title, section_index, section_heading}`，其他模式存 `{document_id, title, chunk_index, score}`。前端按字段渲染标签，缺字段时回退到片段标签。

### 10. 重新分段的实现

重新分段复用导入时的同一套切分函数：读取文档正文（由现有片段正文去前缀后按序拼接还原），按新模式与档位重新切分，替换全部片段行并重建索引。正文还原用「片段正文去前缀 + 按序拼接」，因此手动编辑过的内容会进入新分段的输入。

## UI 设计规范

沿用项目现有设计语言，不新增色板：`--color-page #faf8f5`、`--color-accent #f97316`、`--color-accent-soft #fff4ea`、`--color-accent-border #fed7aa`、slate 中性色、卡片 `rounded-2xl`。间距按 8pt 网格（4 / 8 / 12 / 16 / 24 / 32），可点击元素最小高度 44px，动效时长 150ms（微交互）与 200ms（展开折叠），缓动 `cubic-bezier(0.2, 0, 0, 1)`。

### 组件与状态

| 组件 | 规格 |
|---|---|
| `SegmentModeControl` | 三段分段控件（自动 / 父子 / 自定义），`role="radiogroup"`；选中态 `bg-accent text-white`，未选中 `text-slate-600 hover:bg-accent-soft`；`focus-visible` 2px `accent-border` 焦点环；导入中 `disabled` 并显示 `text-slate-400` |
| `PresetPicker` | 三张档位卡（精细 / 标准 / 粗），每张显示单片段上限与重叠字符数；选中态 2px `accent` 边框 + `accent-soft` 背景；未选中 `border-slate-200`；`custom` 模式未选档位时提交按钮禁用并给出 `aria-describedby` 提示 |
| `SectionTree` | 父段行显示章节标题、片段数与字符数，可折叠（`aria-expanded`）；片段行显示 `#index` 与正文前 80 字；当前定位片段 `bg-accent-soft` + 左侧 2px `accent` 竖条；空文档显示引导文案与两个导入入口 |
| `ChunkEditor` | 正文 `textarea`（最小高度 160px，`focus` 时 `border-accent` + 2px 焦点环）；右上角字数计数，超过 1200 字符转 `text-amber-600` 并禁用保存；按钮组「保存 / 拆分 / 合并 / 取消」；保存中按钮 `disabled` + 脉冲；保存成功 2 秒提示后消失 |
| `RechunkDialog` | 标题「重新分段」；正文说明将按新模式重新切分，含手动编辑时列出「将丢弃 N 处手动编辑」；主按钮「重新分段」为 `accent` 实心，取消为描边；`Esc` 关闭，焦点回到触发按钮 |
| `ChunkErrorBar` | `role="alert"`，展示 422 / 409 的服务端说明（如「修订号已过期，请刷新后重试」），`bg-red-50 text-red-700 border-red-200`（项目已有错误色，不新增） |
| `CitationList`（对话页） | 父子模式标签为「📄 文档标题 › 章节标题」，其他模式为「📄 文档标题 · 片段 #n」；点击分别跳 `/knowledge?doc=<id>&section=<n>` 与 `?doc=<id>&chunk=<n>` |

### 布局与响应式

- ≥1024px：左栏 360px 父段树，右栏片段编辑区，与现有知识库页两栏断点一致。
- <1024px：单列，父段树在上、编辑区在下；操作按钮随内容流排在编辑区末尾并占满整行，不做吸底，避免遮挡正在编辑的正文。
- 导入表单的模式与档位选择放在现有上传区与粘贴区之上，选择结果随导入请求提交。

### 状态覆盖

每个组件覆盖 default / hover / active / focus-visible / disabled / loading / empty / error。加载态用骨架屏脉冲，不用整页遮罩；错误态用页面内 `ChunkErrorBar`，不弹浏览器原生 `alert`。

### 无障碍

分段控件与档位卡使用真实 `input[type=radio]` 或 `role="radio"`，键盘方向键可切换；折叠按钮带 `aria-expanded` 与 `aria-controls`；编辑框有 `label` 关联；错误条 `role="alert"`；焦点环在所有可交互元素上可见。

## Risks / Trade-offs

- 父段注入使单次参考资料变长（最多 3000 字符），模型上下文占用上升 → 用 `PARENT_INJECT_MAX` 与 `SECTION_MAX_CHARS` 两个硬上限约束，并在日志记录实际注入字符数。
- 手动编辑不可撤销，误操作会丢失内容 → 重新分段与编辑都不做历史，改为在界面上给出字数与保存提示，并在重新分段前用对话框明确列出丢弃范围。
- 正文还原依赖「片段正文去前缀」，若前缀被异常数据污染会导致重新分段输入失真 → 还原时按固定前缀格式解析，解析失败时该片段正文整体保留，不做截断。
- 父子模式对 PDF / DOCX 退化为固定窗口，收益有限 → 导入表单在选中 `.pdf` / `.docx` 时提示「该类型无标题结构，父子分段按固定窗口划分」。
- 既有文档默认 `auto`，用户需要手动重新分段才能享受父子结构 → 列表中给含手动编辑标记以外的文档提供「重新分段」入口，不做批量迁移。

## Migration Plan

1. `ensure_schema()` 幂等加列：`knowledge_documents` 四列、`knowledge_chunks` 两列，既有行取默认值（`auto` / 空 / 1 / false）。
2. 既有文档不重新分段，行为不变；`kb-reindex` 兼容新字段，索引内容与片段行仍一一对应。
3. 回滚：加列可保留，旧代码忽略新列即可；不需要数据回滚。
4. 归档顺序：本 change 必须在 `add-knowledge-base-rag` 之后归档。

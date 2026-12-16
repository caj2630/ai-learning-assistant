# Tasks

## 1. 数据模型与迁移

- [x] 1.1 在 `app/models.py` 给 `KnowledgeDocument` 增加 `chunk_mode` / `chunk_preset` / `revision` / `has_manual_edits`，给 `KnowledgeChunk` 增加 `section_index` / `section_heading`，并在 `app/services/knowledge.py` 的 `ensure_schema()` 中幂等加列；验证：`uv run pytest tests/test_knowledge_schema.py` 新增用例通过，既有库文件升级后旧文档默认 `auto`、修订号为 1
- [x] 1.2 在 `app/services/knowledge.py` 定义 `CHUNK_PRESETS` / `AUTO_PRESET` / `SECTION_WINDOW` / `SECTION_MAX_CHARS` / `PARENT_INJECT_MAX` / `REFERENCE_MAX_CHARS` 常量；验证：`uv run ruff check app tests` 通过，且 `tests/test_knowledge_schema.py` 断言三档数值与规格一致

## 2. 分段策略

- [x] 2.1 把 `chunk_text()` 改为接受模式与档位参数，`auto` 模式输出与改造前逐字一致；验证：`tests/test_knowledge_chunking.py` 中「auto 模式与旧实现输出一致」用例通过
- [x] 2.2 实现父段划分（每个 `#`~`###` 标题开启一个父段、只有标题无正文的不生成父段、第一个标题前的正文归入空标题父段、无标题退化为 1200 字符窗口）与父段内片段切分；验证：`tests/test_knowledge_chunking.py` 覆盖含标题、无标题、标题下无正文、首个标题前有正文、四级标题留在正文五种场景
- [x] 2.3 实现三档分块的片段上限与重叠；验证：`tests/test_knowledge_chunking.py` 断言精细档片段正文不超过 400 字符且重叠 60 字符，标准与粗档同理
- [x] 2.4 实现「片段正文去前缀后按序拼接」的正文还原函数，供重新分段使用；验证：`tests/test_knowledge_chunking.py` 断言还原结果与原始正文一致，前缀格式异常时整段保留

## 3. 导入与重新分段接口

- [x] 3.1 导入接口接受 `chunk_mode` 与 `chunk_preset`，非法取值返回 422 且不创建文档；验证：`tests/test_knowledge.py` 新增用例通过
- [x] 3.2 文档列表与详情返回分段模式、档位、修订号、手动编辑标记，详情在父子模式下按父段分组；验证：`tests/test_knowledge.py` 断言分组结构与父段字段
- [x] 3.3 实现 `POST /api/knowledge/documents/{id}/rechunk`：校验归属与修订号、含手动编辑且未确认时返回 409、确认后重切并重建索引；验证：`tests/test_knowledge.py` 覆盖三种场景并断言索引条目数等于片段数
- [x] 3.4 更新 `docs/knowledge-base.md` 的导入参数与重新分段说明；验证：文档中的请求示例可直接对本地服务执行成功

## 4. 片段编辑接口

- [x] 4.1 实现 `PATCH /api/knowledge/documents/{id}/chunks/{chunk_index}`：正文 1–1200 字符、服务端重写前缀、重建该文档索引、修订号加一；验证：`tests/test_knowledge_edit.py` 断言改后新词可检索、空正文与超长返回 422、他人文档返回 404
- [x] 4.2 实现拆分接口（位置相对正文、越界 422）与合并接口（同父段相邻、跨父段 409、序号重排）；验证：`tests/test_knowledge_edit.py` 覆盖四个场景并断言检索结果中无残留片段
- [x] 4.3 实现修订号校验与分块配额前置校验；验证：`tests/test_knowledge_edit.py` 断言过期修订号返回 409 且数据未变、拆分超配额返回 409 且数据未变
- [x] 4.4 更新 `docs/knowledge-base.md` 的片段编辑接口说明；验证：文档中的请求示例可直接对本地服务执行成功

## 5. 检索与参考资料注入

- [x] 5.1 检索结果返回 `section_index` 与 `section_heading`，非父子模式为空；验证：`tests/test_knowledge.py` 检索用例断言两个字段
- [x] 5.2 父子模式下按父段去重注入（最多 3 个父段、单父段截断 1200 字符、总长 3000 字符、截断标注），其他模式保持片段级注入；验证：`tests/test_chat.py` 新增用例断言同父段只注入一次、四父段只注入三个、截断标注存在
- [x] 5.3 引用来源按模式落库（父段字段或片段序号）并在历史接口返回；验证：`tests/test_chat.py` 断言流式与非流式路径的 citations 结构一致
- [x] 5.4 更新 `docs/chat.md` 的引用来源结构说明；验证：文档中的字段与接口实际返回一致

## 6. 前端导入与父段树

- [x] 6.1 在 `src/api.ts` 与 `src/types.ts` 补齐分段模式、档位、父段分组、修订号、手动编辑标记的类型与请求方法；验证：`npm run build` 与 `npm run lint` 通过且新文件无警告
- [x] 6.2 实现 `SegmentModeControl` 与 `PresetPicker` 并接入上传与粘贴表单，提交时携带模式与档位；验证：浏览器实跑导入一篇文档，列表显示所选模式
- [x] 6.3 改造详情区为 `SectionTree`（父段行可折叠、片段行可定位、支持 `?doc=&section=` 深链高亮）；验证：浏览器实跑父子模式文档，分组与深链定位正确，1280px 与 390px 视口无横向溢出

## 7. 前端片段编辑与重新分段

- [x] 7.1 实现 `ChunkEditor`（正文字数计数、保存 / 拆分 / 合并 / 取消、loading 与错误条）；验证：浏览器实跑改片段后保存成功、检索测试能命中新词，错误条在 409 时出现
- [x] 7.2 实现 `RechunkDialog`（模式与档位选择、丢弃手动编辑提示、确认后提交）；验证：浏览器实跑对含手动编辑的文档重新分段，未确认时被拒绝，确认后片段重建
- [x] 7.3 对话页 `CitationList` 按父段或片段渲染标签并跳转对应深链；验证：浏览器实跑两种模式的引用标签与跳转定位
- [x] 7.4 更新 `docs/knowledge-base.md` 的界面说明；验证：文档描述与实跑界面一致

## 8. 集成验证

- [x] 8.1 后端全量 `uv run pytest` 与 `uv run ruff check app tests` 通过，且通过数不低于改造前基线；验证：命令实际输出
- [x] 8.2 前端 `npm run build` 与 `npm run lint` 通过；验证：命令实际输出
- [x] 8.3 端到端实跑：导入（三种模式）→ 检索 → 对话引用 → 编辑 / 拆分 / 合并 → 重新分段 → 删除；验证：每步接口返回与界面状态符合规格
- [x] 8.4 `openspec validate add-knowledge-chunking-control --strict` 通过；验证：命令实际输出

## Workflow follow-up

- 本 change 必须在 `add-knowledge-base-rag` 归档之后归档。
- 归档后确认 `openspec/specs/knowledge-chunking/spec.md` 的 Purpose 已写入且无 TBD 占位。

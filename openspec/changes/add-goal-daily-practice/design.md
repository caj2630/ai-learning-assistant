# Design

## Context

动机与范围见 `proposal.md`，行为契约见 `specs/daily-practice/spec.md`。当前实现（已归档 `add-daily-python-practice`）提供了可复用的零件：

- `DailyContent` 全局表 + `app/services/daily.py`：Exercism 目录抓取、按日期取模选题、Markdown 题面归一化、幂等入库（`daily_contents` 按 `(track, for_date)` 唯一）。
- `LLMClient`（`app/services/llm.py`）支持 OpenAI 兼容 JSON 模式调用，已有 Pydantic 草稿校验（`PlanDraft`）与失败抛 `LLMError` 的模式。
- 知识库检索：`services/knowledge.py#search(db, user, query, top_k)` 与 `build_reference_block(db, hits)` 可直接返回参考资料提示词块与引用列表。
- 计划任务创建 `POST /api/exams/{exam_id}/plan/tasks` 与知识库文本导入 `POST /api/knowledge/documents/text` 已存在且带鉴权/配额。
- SQLite 无迁移工具：新表由启动时 `create_all()` 创建；产品时区固定 `Asia/Shanghai`（`services/daily.py#product_today`）。
- 开发库实证：目标为 `英语四级`、`Python 二级` 等自由文本，其下有科目/章节与计划任务；知识库存在 `英语四级备考讲义.md`、`Python二级备考讲义.md` 等资料。
- 前端无 Markdown 渲染库，正文统一 `whitespace-pre-wrap` 纯文本展示。

## Goals / Non-Goals

**Goals:**

- 以学习目标（`Exam`）为出题单位，混合供给（题库源 + 知识库参考的 LLM 生成），局部失败不影响其他目标。
- 每用户每目标每天只生成一次，夜间预生成 + 请求时懒生成兜底；无学习目标时清晰引导。
- 保留已跑通的 Exercism 源链路与 `daily_contents` 全局缓存，不重复抓取。

**Non-Goals:**

- 在线判题/自动批改、选择题选项与客观题判分。
- 跨用户共享 LLM 生成结果、按科目拆成多道题、过期目标的历史补题。
- 题库源映射的通用识别（v1 仅名称含 `python` 映射 Exercism，其余走 LLM）。

## Decisions

### 1. 新增 `daily_practices` 表，`daily_contents` 保留为题库源缓存

```
daily_practices
  id            PK
  user_id       FK users CASCADE, indexed
  exam_id       FK exams CASCADE, indexed       -- 学习目标
  for_date      DATE                             -- 产品时区日期
  subject_id    FK subjects SET NULL, nullable   -- 可匹配的科目
  subject_name  VARCHAR(200), nullable
  title         VARCHAR(200)
  body          TEXT                             -- 题干（纯文本）
  answer        TEXT, nullable                   -- 参考答案（题库源题可为空）
  explanation   TEXT, nullable                   -- 解析
  generated_by  VARCHAR(20)                      -- "source" | "llm"
  source_name   VARCHAR(100), nullable
  source_url    VARCHAR(500), nullable
  license       VARCHAR(40), nullable
  meta          JSON                             -- references 引用列表等
  created_at    DATETIME
  UNIQUE(user_id, for_date, exam_id)
```

- 按用户与目标存储，而不是复用 `daily_contents`：LLM 内容依赖用户的目标、知识库与进度，无法跨用户共用；而 Exercism 题面仍全局共用，`daily_contents` 继续按 `(track, for_date)` 缓存，`ensure_daily_content` 无需改动。
- `exam_id` 用 CASCADE：删除学习目标时连带清理该目标的每日练习；`subject_id` 用 SET NULL，与现有计划任务对科目的语义一致。
- 备选「把练习塞进 Recommendation.payload」：与推荐生命周期耦合、不便于按目标唯一约束与局部更新，放弃。

### 2. 目标选取：未过期考试按日期升序取前 N 个

- `active_goals(db, user, today)`：`Exam.user_id == user.id` 且 `Exam.exam_date >= today`，按 `(exam_date, id)` 升序，取前 `settings.daily_practice_max_goals`（默认 3）。
- 过期目标不出题；无目标直接返回空 `goals`，不触发任何抓取或 LLM 调用。
- 备选「按今日有任务的科目出题」：目标维度才是用户心智单位，且没有今日任务时仍需有题，放弃。

### 3. 混合供给：目标名匹配源优先，否则知识库参考的 LLM 生成

- `match_source(exam) -> str | None`：v1 判断 `"python" in exam.name.lower()` 返回 `"python"`，其余返回 `None`。独立的小函数便于后续扩展成映射表/适配器注册，不改数据模型。
- Python 目标：调用 `ensure_daily_content(db, for_date)` 取当日 Exercism 题（已归一化纯文本）；构造 `DailyPractice(generated_by="source", source_* 来自缓存, answer/explanation 为 None)`。若源抓取失败且 LLM 可用，回退到 LLM 生成；否则记为不可用（不写记录）。
- 其他目标：
  - 构造上下文：目标名、`exam_date`、剩余天数、`daily_minutes`、目标下科目与章节名、今日与逾期未完成任务的标题/科目。
  - 知识库参考：以 `目标名 + 科目名/章节名` 为查询词调用 `search(db, user, query, top_k=3)`，命中后用 `build_reference_block` 生成提示词块与引用列表；未命中不注入。
  - 新增 `LLMClient.generate_practice(context, references) -> PracticeDraft`：新系统提示词 `PRACTICE_SYSTEM_PROMPT`，模型配置新增 `llm_practice_model`（默认 `deepseek-chat`，环境变量 `LLM_PRACTICE_MODEL`）。`PracticeDraft` 校验 `title`、`body`、`answer`、`explanation` 必填长度上限与可选 `subject_name`；校验失败按 `LLMError` 处理。
  - `subject_id` 匹配：若 LLM 返回的 `subject_name` 与目标下某科目名称完全相同（去空白），记录该科目；否则 `subject_id` 为空、只保留 `subject_name`。
  - LLM 未配置 Key / 调用失败 / 校验失败：记日志，该目标不写记录，`practice` 为 null；不影响其他目标。

### 4. 缓存、幂等与生成时机

- `ensure_daily_practice(db, user, exam, for_date, llm)`：先查 `(user_id, for_date, exam_id)`，存在直接返回；生成后插入，捕获 `IntegrityError` 回滚并返回已存在行（防并发重复写入）。同一行内容生成后不覆盖。
- `GET /api/daily/practice` 在请求时对缺失目标调用 `ensure_daily_practice`（懒生成）；夜间/手动任务遍历所有有未过期目标的用户预生成。正常情况请求命中缓存，不调用 LLM。
- 单次 LLM 调用超时沿用 `llm_timeout_seconds`；最多 3 个目标顺序生成，没有并行，控制成本与复杂度。
- 调度/CLI 复用 `app/jobs/daily_practice.py` 与 `app/cli.py fetch-daily [--date]`，`run_daily_practice` 改为遍历用户目标并返回生成的练习数；沿用 `seconds_until_next_run(daily_practice_at_utc)`。

### 5. 查询接口与响应结构

`GET /api/daily/practice`（`Depends(get_current_user)`，注入 `get_llm_client`）：

```json
{
  "date": "2026-12-15",
  "goals": [
    {
      "exam_id": 4,
      "goal_name": "英语四级",
      "exam_date": "2027-02-06",
      "days_left": 53,
      "practice": {
        "title": "阅读理解：主旨题练习",
        "body": "题干纯文本……",
        "answer": "B",
        "explanation": "解析……",
        "subject_id": 3,
        "subject_name": "阅读",
        "generated_by": "llm",
        "source_name": null,
        "source_url": null,
        "license": null,
        "references": [{"document_id": 2, "title": "英语四级备考讲义.md"}]
      }
    },
    {"exam_id": 3, "goal_name": "Python 二级", "exam_date": "2027-02-17", "days_left": 64, "practice": null}
  ]
}
```

- `days_left = (exam_date - today).days`（>= 0）；`practice` 为 null 表示该目标今日不可用。
- 移除旧的单题结构与 `is_stale` 回退：按目标实时补生成，不再回退历史日期。
- 未登录 401；无目标 `goals: []`。

### 6. 前端按学习目标分组

- `DailyPracticePage.tsx` 只请求 `/api/daily/practice`（目标信息已内嵌，不再单独请求考试列表）。
- 每个目标一张目标卡：名称、考试日期/倒计时（今天 / 还有 N 天）、练习卡片（科目标签、标题、`pre-wrap` 题干、`details` 折叠的参考答案与解析——`answer`/`explanation` 都为空时不渲染、来源署名链接或「AI 生成」标识 + 参考资料名称列表）。
- `practice == null` 的目标卡显示「今日练习暂不可用，可稍后重试」；`goals` 为空显示空态并提供去 `/plan` 创建学习目标的链接。
- 动作复用现有接口：「加入今日计划」`POST /api/exams/{exam_id}/plan/tasks`（`scheduled_date` 取接口 `date`，标题 `{goal_name}·每日一练：{title}`，`est_minutes: 30`，`subject_id` 取练习匹配科目），成功按 `${date}:${exam_id}` 记住已添加并禁用；「存入知识库」`POST /api/knowledge/documents/text`（图题 + 参考答案 + 解析 + 来源说明），失败/超配额展示错误。

## Risks / Trade-offs

- [LLM 生成的参考答案可能不准确] → 提示词要求先依据参考资料再作答并给出解析；页面暴露解析与参考资料让考生核对，并标注 AI 生成；v1 不做自动判分，避免误导评分。
- [任意目标名识别有限] → v1 仅名称含 `python` 走题库源，其余统一走 LLM；识别函数独立，后续可加映射表。
- [首次访问/夜间批量 LLM 成本与延迟] → 每人每天最多 3 个目标、每目标一次调用、按 `(user, date, goal)` 缓存；夜间预生成让白天请求命中缓存；无 Key 时仅题库源可用并局部降级。
- [懒生成并发重复调用] → 唯一约束保证不写重复行；极端情况下可能多一次 LLM 调用，可接受。
- [知识库检索噪声] → 查询词限定为目标名 + 科目/章节，top_k 小；命中才注入并记录引用，未命中按无资料生成。
- [接口响应结构不兼容旧前端] → 前后端同版本发布；归档前仅本仓库自用，无外部消费者。

## Migration Plan

1. 部署时启动自动 `create_all()` 建 `daily_practices` 表；`daily_contents` 原样保留（已有当日 Exercism 缓存可直接复用）。
2. 用 `python -m app.cli fetch-daily` 预生成本日各用户目标练习，或开启 `enable_scheduler` 等待每日任务；未预生成时首次访问补齐。
3. 回滚：恢复旧版后端与页面即可；新表保留不影响旧代码（旧代码不读取 `daily_practices`）。

## Open Questions

- 后续是否把练习升级为可自动判分的客观题（选项 + 正确答案），需要调整题目结构与前端交互；v1 用「题干 + 参考答案 + 解析」的文字结构，不影响本次数据模型与任务拆分。

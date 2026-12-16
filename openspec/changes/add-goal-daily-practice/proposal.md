# Proposal

## Why

`add-daily-python-practice` 已归档：每日一练是平台全局固定的 Python 题目，不区分考生。考生真正的学习单位是「学习目标」（`Exam`，如开发库中的「英语四级」「Python 二级」）；一个准备英语四级的考生打开 `/practice` 看到的却是 Python 题。每日一练需要改为按考生自己的学习目标出题，才能与学习计划、复习节奏对齐。

## What Changes

- 出题单位改为考生的学习目标（`Exam`）：取考试日期不早于今天的目标，按考试日期升序最多取 3 个；已过期目标不参与；没有学习目标时不出题。
- 混合供给：
  - 名称匹配题库源的目标（当前为名称含 `python` 的目标）复用 Exercism 抓取链路，`daily_contents` 继续作为全局题库源缓存（同日期多用户共用一次抓取）。
  - 其他目标优先检索该考生与该目标相关的知识库内容作为参考资料，由 LLM 生成一道包含题干、参考答案与解析的练习；没有命中资料时按目标名称、科目/章节、今日与逾期任务、剩余天数生成。
  - 未配置 LLM Key 或 LLM 调用失败时，该目标当日练习置空并标记不可用，其他目标不受影响。
- 新增按 `(user_id, for_date, exam_id)` 存储的每日练习表 `daily_practices`，缓存一天一次；夜间批处理预生成，请求时对缺失目标懒生成补全；同一天重复触发幂等不覆盖。
- **BREAKING**：`GET /api/daily/practice` 响应由「单题 + 回退最近一期」升级为按学习目标分组的结构 `{date, goals: [{exam_id, goal_name, exam_date, days_left, practice: {...} | null}]}`；移除全局回退最近一期语义。
- `/practice` 页面改为按学习目标分组的题卡：目标名、考试倒计时、所属科目标签、题面、可展开的参考答案与解析、来源署名或知识库引用；目标无练习时显示不可用提示；无学习目标时显示引导创建学习目标的空态。
- 「加入今日计划」改为加入该题所属目标对应的考试（有匹配科目时带上 `subject_id`）；「存入知识库」复用现有文本导入接口并包含参考答案与解析。
- 每日抓取调度与 `fetch-daily` 命令扩展为按用户的学习目标预生成当日练习，保留按日期补生成参数。
- 不做：在线判题/自动批改、选择题题库格式、跨用户共享 LLM 生成结果、逐科目拆成多道题。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `daily-practice`: 由「全局 Python 每日一题」升级为「按学习目标驱动的每日练习」：目标选取与上限、混合供给与局部降级、带参考答案/解析的练习结构、按用户与目标缓存与查询接口、按目标分组的页面呈现与加入计划/存入知识库动作。

## Impact

- 后端：`app/models.py`（新增 `DailyPractice` 表，保留 `DailyContent` 作为题库源缓存）、`app/services/daily.py`（目标选取、混合供给、知识库参考、LLM 出题、按用户缓存）、`app/services/llm.py`（新增每日练习生成提示词与结构化草稿校验）、`app/schemas.py`、`app/routers/daily.py`、`app/jobs/daily_practice.py`、`app/cli.py`、`app/config.py`（目标上限、练习生成模型）。
- 数据库：新增 `daily_practices` 表，`UNIQUE(user_id, for_date, exam_id)`；启动时 `create_all()` 建表，无迁移。`daily_contents` 已有数据继续有效。
- 前端：改写 `src/pages/DailyPracticePage.tsx`，调整 `src/types.ts`、`src/api.ts`；导航结构不变，无需改动 `app-shell`。
- 依赖：无新增。
- 测试：扩展 `backend/tests/test_daily_practice.py` 覆盖目标选取、混合供给、LLM 失败降级、知识库参考、缓存幂等与接口结构。
- 文档：更新 `docs/daily-practice.md`。
- 兼容性：`/practice` 前端与后端同版本发布；旧响应结构不再返回。

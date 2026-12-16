# 每日一练（daily-practice）

按考生的**学习目标**（`Exam`，即「学习目标」卡片中的考试，如「英语四级」「Python 二级」）提供每日练习：有题库源映射的目标复用开源题库，其余目标结合考生的知识库资料由 LLM 生成。每位考生每天每个生效目标最多一道练习，按 `(user_id, for_date, exam_id)` 缓存一天一次。

## 目标选取规则

- 取考生名下 `exam_date >= 今天（Asia/Shanghai）` 的学习目标，按 `(exam_date, id)` 升序，最多 3 个（`DAILY_PRACTICE_MAX_GOALS`）。
- 已过期目标不参与；没有学习目标时不出题，接口返回空列表。
- 响应中的 `days_left = (exam_date - 今天).days`。

## 混合供给

| 目标 | 供给方式 |
|---|---|
| 名称含 `python`（不区分大小写） | 题库源适配：复用 Exercism 抓取，题面归一化为可读纯文本，保留来源名称 / MIT 许可 / 原文链接；同一日期多用户共用 `daily_contents` 缓存；无参考答案与解析 |
| 其他目标（如「英语四级」） | 先按 `目标名称 + 科目/章节` 检索该考生知识库（top_k=3），命中的片段与引用注入提示词；再由 LLM 生成标题、题面、参考答案、解析与所属科目；返回引用来源 |
| LLM 未配置 API Key / 调用失败 / 结构化校验失败 | 仅该目标当日 `practice` 为 `null`（其他目标不受影响），不写半成品；题库源抓取失败时若 LLM 可用则回退 LLM 生成 |

- LLM 生成内容按 `PracticeDraft` 校验：`title`、`body`、`answer`、`explanation` 必填且非空；`subject_name` 可选，若与目标下某科目名称一致则关联 `subject_id`。
- 知识库引用只使用当前考生自己的文档（检索按 `user_id` 过滤）。

## 数据存储

- `daily_contents`（全局，`UNIQUE(track, for_date)`）：题库源当日缓存（目前仅 `track='python'`）。
- `daily_practices`（按用户与目标，`UNIQUE(user_id, for_date, exam_id)`）：每个目标当日的练习，包含 `title` / `body` / `answer` / `explanation` / `subject_id` / `subject_name` / `generated_by`（`source` 或 `llm`）/ `source_name` / `source_url` / `license` / `meta`（`references` 引用列表）。已存在的记录不覆盖。

## 查询接口

```bash
curl -b cookies.txt http://localhost:8000/api/daily/practice
```

响应（当日缺失的目标会在请求时懒生成并写入缓存）：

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
        "answer": "A",
        "explanation": "解析……",
        "subject_id": 3,
        "subject_name": "阅读",
        "generated_by": "llm",
        "source_name": null,
        "source_url": null,
        "license": null,
        "references": [{"document_id": 2, "title": "英语四级备考讲义.md", "chunk_index": 0, "score": 1.0}]
      }
    },
    {
      "exam_id": 3,
      "goal_name": "Python 二级",
      "exam_date": "2027-02-17",
      "days_left": 64,
      "practice": {
        "title": "Rational Numbers",
        "body": "A rational number is defined as ...",
        "answer": null,
        "explanation": null,
        "subject_id": null,
        "subject_name": null,
        "generated_by": "source",
        "source_name": "Exercism",
        "source_url": "https://exercism.org/tracks/python/exercises/rational-numbers",
        "license": "MIT",
        "references": []
      }
    }
  ]
}
```

- 未登录返回 401；没有任何学习目标时返回 `goals: []`。
- 某目标练习不可用时 `practice` 为 `null`（页面显示「今日练习暂不可用」），其余目标正常返回。
- 响应中不再包含旧的单题字段与 `is_stale` 回退。

## 预生成命令与调度

```bash
cd backend
# 为所有有未过期学习目标的考生预生成今天（Asia/Shanghai）的练习
python -m app.cli fetch-daily
# 按指定日期补生成
python -m app.cli fetch-daily --date 2026-12-15
```

- 输出 `daily practices ready: N`（N 为目标练习可用数，含已缓存记录）。
- 定时调度：`ENABLE_SCHEDULER=true` 时随服务启动，默认 `DAILY_PRACTICE_AT_UTC=16:05`（北京时间次日 00:05）；调度默认关闭，可手动执行 `fetch-daily` 或访问接口时懒生成。
- 单个目标生成失败只记录日志，不影响其他考生与目标，也不影响服务其他功能。

## 配置

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `DAILY_PRACTICE_MAX_GOALS` | `3` | 每位考生每天最多覆盖的学习目标数 |
| `LLM_PRACTICE_MODEL` | `deepseek-chat` | 每日练习生成使用的模型 |
| `DAILY_PRACTICE_REPO` | `exercism/python` | 题库源仓库（`owner/repo`） |
| `GITHUB_TOKEN` | 空 | 可选，提升 GitHub API 限流上限 |
| `DAILY_PRACTICE_TIMEOUT_SECONDS` | `10` | 题库源抓取请求超时（秒） |
| `DAILY_PRACTICE_AT_UTC` | `16:05` | 每日预生成时间（UTC，`HH:MM`） |

## 页面动作（复用现有接口）

`/practice` 按学习目标分组展示：目标名称、考试日期与倒计时、科目标签、题面、可展开的参考答案与解析、来源署名或「AI 生成」与参考资料；目标练习为 `null` 时显示不可用提示；没有学习目标时展示引导去 `/plan` 创建的空态。

- 「加入今日计划」：复用 `POST /api/exams/{exam_id}/plan/tasks`，加入练习所属目标；标题 `{目标名}·每日一练：{练习标题}`，`est_minutes: 30`，计划日期取接口 `date`，练习有匹配科目时带 `subject_id`；成功后按 `${date}:${exam_id}` 防重复。
- 「存入知识库」：复用 `POST /api/knowledge/documents/text`，正文包含题面、参考答案、解析与来源说明（题库源署名或许可，或 AI 生成与参考资料标题）；失败或超配额展示错误。

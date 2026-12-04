# Dashboard 接口（dashboard）

```bash
curl -b cookies.txt http://localhost:8000/api/dashboard/summary
```

响应字段与口径：

```json
{
  "today": {"total": 3, "completed": 1, "pending": 2, "recommendation_count": 3},
  "streak_days": 4,
  "total_minutes": 320,
  "week_minutes": 120,
  "completion_rate": 0.5,
  "subjects": [{"subject_id": 1, "name": "听力", "total": 4, "completed": 2, "progress": 0.5}],
  "trend": [{"date": "2026-06-04", "minutes": 30, "completed": 2}]
}
```

## 指标口径

| 指标 | 定义 |
|---|---|
| `today.total` | 计划日期 = 今天（用户本地时区）的任务数 |
| `today.completed` | 上述任务中状态为 `done` 的数量 |
| `today.pending` | `today.total - today.completed` |
| `today.recommendation_count` | 今日推荐条目数 |
| `streak_days` | 连续打卡的自然日数；今天已打卡则从今天回溯，未打卡则从昨天回溯，中断即停 |
| `total_minutes` | 该用户所有学习时长之和 |
| `week_minutes` | 本周（周一起，用户本地时区）学习时长之和 |
| `completion_rate` | 已完成任务数 / 全部计划任务数 |
| `subjects[].progress` | 该科目已完成任务数 / 该科目任务数 |
| `trend` | 近 7 天（含今天）每日学习时长与完成任务数 |

## 时区

"今天"与"本周"均按用户 `timezone`（默认 `Asia/Shanghai`）计算。

前端不持有时区逻辑：**以 `trend` 数组末项日期作为"今天"**（后端 trend 为 `today-6 … today`），用于今日任务过滤、考试倒计时与日历高亮。

## 页面布局

Dashboard 为三栏工作台：左侧应用侧边栏（`components/Sidebar.tsx`）、中间双列卡片主区、右侧窄栏。

| 区块 | 组件 | 数据来源 |
|---|---|---|
| 问候卡 + 今日进度条 | `GreetingCard` | `dashboard.today` |
| 四项指标 | `MetricTiles` | `week_minutes` / `streak_days` / `subjects[].completed` 求和 / `completion_rate` |
| 今日学习目标 | `TodayTasksCard` | `GET /api/exams` + 各 `GET /api/exams/{id}/plan`，前端按 `scheduled_date === 今天` 过滤 |
| AI 学习建议 | `AiAdviceCard` | `GET /api/recommendations/today`、`POST /api/recommendations/{id}/adopt` |
| 本周学习趋势 | `TrendCard` | `dashboard.trend`（今日柱高亮） |
| AI 对话 | `ChatPlaceholder` | 静态占位 |
| 学习目标倒计时 | `ExamGoalsCard` | `GET /api/exams`，与今天做自然日差 |
| 学习日历 | `StudyCalendarCard` | `GET /api/logs?from=&to=`（按月），`completed` 为真的日期标记为已打卡 |
| 学习提醒 | `RemindersPlaceholder` | 静态占位 |

## 前端聚合口径

- **"今天"**：`dashboard.trend` 末项日期。
- **今日任务**：跨全部考试合并后按「未完成优先 → position → id」排序。
- **完成任务数**：`subjects[].completed` 求和，即有科目归属的已完成任务数；无科目任务不计入。
- **勾选打卡**：`POST /api/logs` 带 `task_id` 与 `completed`，成功后刷新 `dashboard` / `plan` / `logs` / `recommendations` 四个缓存键。
- **快速添加**：`POST /api/exams/{id}/plan/tasks`，目标为考试列表首项（多考试时在输入框下方明示），`est_minutes` 固定 30。
- **本周时长**：按小时展示，保留一位小数。

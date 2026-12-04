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

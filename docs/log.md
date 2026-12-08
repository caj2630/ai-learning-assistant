# 学习记录接口（study-log）

所有接口需携带会话 Cookie：`curl -b cookies.txt ...`。

## 打卡与记录

`completed` 控制打卡状态；`duration_minutes` 取值 `0–1440`；`mastery` 取值 `1–5`；`log_date` 缺省为当前用户本地时区的今天。

```bash
# 完成任务
curl -b cookies.txt -X POST http://localhost:8000/api/logs \
  -H 'Content-Type: application/json' \
  -d '{"task_id":1,"completed":true}'

# 取消完成
curl -b cookies.txt -X POST http://localhost:8000/api/logs \
  -H 'Content-Type: application/json' \
  -d '{"task_id":1,"completed":false}'

# 记录时长、掌握度与备注
curl -b cookies.txt -X POST http://localhost:8000/api/logs \
  -H 'Content-Type: application/json' \
  -d '{"task_id":1,"duration_minutes":40,"mastery":4,"note":"精听两遍"}'

# 无任务的独立学习记录
curl -b cookies.txt -X POST http://localhost:8000/api/logs \
  -H 'Content-Type: application/json' \
  -d '{"completed":true,"duration_minutes":25,"note":"复习单词"}'
```

## 历史查询

```bash
curl -b cookies.txt 'http://localhost:8000/api/logs?from=2026-06-01&to=2026-06-30'
```

每条记录除自身字段外还带 `task_title`（关联任务的标题，任务已删除或记录未关联任务时为 `null`）。

## 当日打卡状态

```bash
curl -b cookies.txt 'http://localhost:8000/api/logs/checkin?on=2026-06-10'
```

返回 `{"log_date":"...","checked_in":true|false}`。当天至少完成一个任务即视为已打卡。

## 时区

记录按用户 `timezone` 的本地自然日归属；跨午夜时以本地日期为准（默认 `Asia/Shanghai`）。

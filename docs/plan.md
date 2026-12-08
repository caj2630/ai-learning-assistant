# 学习计划接口（study-plan）

所有接口需携带会话 Cookie：`curl -b cookies.txt ...`。

## 考试

```bash
# 创建（考试日期不能早于今天，否则 422）
curl -b cookies.txt -X POST http://localhost:8000/api/exams \
  -H 'Content-Type: application/json' \
  -d '{"name":"四级","exam_date":"2026-06-15","daily_minutes":90}'

# 列表 / 详情
curl -b cookies.txt http://localhost:8000/api/exams
curl -b cookies.txt http://localhost:8000/api/exams/1

# 更新 / 删除
curl -b cookies.txt -X PUT http://localhost:8000/api/exams/1 \
  -H 'Content-Type: application/json' \
  -d '{"name":"四级","exam_date":"2026-06-20","daily_minutes":60}'
curl -b cookies.txt -X DELETE http://localhost:8000/api/exams/1
```

## 科目与章节

```bash
curl -b cookies.txt -X POST http://localhost:8000/api/exams/1/subjects \
  -H 'Content-Type: application/json' -d '{"name":"听力"}'

curl -b cookies.txt -X POST http://localhost:8000/api/subjects/1/chapters \
  -H 'Content-Type: application/json' -d '{"name":"短对话"}'

curl -b cookies.txt -X PUT http://localhost:8000/api/subjects/1 \
  -H 'Content-Type: application/json' -d '{"name":"听力理解"}'
curl -b cookies.txt -X PUT http://localhost:8000/api/chapters/1 \
  -H 'Content-Type: application/json' -d '{"name":"长对话"}'

curl -b cookies.txt -X DELETE http://localhost:8000/api/subjects/1
curl -b cookies.txt -X DELETE http://localhost:8000/api/chapters/1
```

删除被计划引用的章节需显式确认，否则返回 `409`（`detail` 会给出受影响的任务数）；
确认后引用该章节的计划任务一并删除，对应打卡记录保留（`task_id` 置空）：

```bash
curl -b cookies.txt -X DELETE 'http://localhost:8000/api/chapters/1?confirm=true'
```

删除科目无需确认：其下章节随科目级联删除，引用这些章节的任务同样被移除，
仅归属该科目但未指定章节的任务保留（`subject_id` 置空）。

## 计划任务

```bash
curl -b cookies.txt http://localhost:8000/api/exams/1/plan

curl -b cookies.txt -X POST http://localhost:8000/api/exams/1/plan/tasks \
  -H 'Content-Type: application/json' \
  -d '{"subject_id":1,"chapter_id":1,"scheduled_date":"2026-06-10","title":"精听短对话","est_minutes":40}'

curl -b cookies.txt -X PUT http://localhost:8000/api/plan/tasks/1 \
  -H 'Content-Type: application/json' -d '{"title":"精听短对话（二）"}'

curl -b cookies.txt -X DELETE http://localhost:8000/api/plan/tasks/1
```

## AI 生成与保存

生成返回草稿但**不落库**；校验不通过返回 `502`。

```bash
curl -b cookies.txt -X POST http://localhost:8000/api/exams/1/plan/generate
```

将草稿（或用户编辑后的草稿）保存；`replace=true` 会替换现有任务：

```bash
curl -b cookies.txt -X POST 'http://localhost:8000/api/exams/1/plan/apply?replace=true' \
  -H 'Content-Type: application/json' \
  -d '{
    "subjects":[{"name":"听力","chapters":[{"name":"短对话"}]}],
    "tasks":[{"subject":"听力","chapter":"短对话","phase":"基础","day_offset":0,"title":"精听短对话","est_minutes":40}]
  }'
```

## 动态重排

先预览（不保存），再确认应用：

```bash
curl -b cookies.txt -X POST http://localhost:8000/api/exams/1/plan/reschedule
curl -b cookies.txt -X POST 'http://localhost:8000/api/exams/1/plan/reschedule?confirm=true'
```

重排只调整未完成任务；已完成任务及其记录保持不变。

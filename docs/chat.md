# AI 对话（chat）

## 接口

```bash
# 历史消息（按时间正序，最多 100 条）
curl -b cookies.txt http://localhost:8000/api/chat/messages

# 发送消息，返回用户消息与助手回复
curl -b cookies.txt -X POST http://localhost:8000/api/chat/messages \
  -H 'Content-Type: application/json' \
  -d '{"content":"这周该优先复习哪一科？"}'

# 清空自己的对话记录
curl -b cookies.txt -X DELETE http://localhost:8000/api/chat/messages

# 查看助手能看到的数据（用于自查回答依据）
curl -b cookies.txt http://localhost:8000/api/chat/context
```

发送成功返回 `201`，body 形如：

```json
{
  "user_message": {"id": 1, "role": "user", "content": "…", "generated_by": "llm", "created_at": "…"},
  "assistant_message": {"id": 2, "role": "assistant", "content": "…", "generated_by": "rules", "created_at": "…"}
}
```

`generated_by` 为 `llm` 表示模型生成，`rules` 表示模型不可用时的规则兜底。

## 上下文

每次发送时，后端把以下数据拼成 JSON 注入 system prompt（`app/services/chat.py: build_context`）：

- 今天日期与用户时区
- 考试列表：名称、考试日期、剩余天数、每日可投入时长
- 统计：连续打卡天数、本周/累计学习时长、计划完成率、今日任务数与完成数
- 各科目进度
- 今日任务、逾期任务（各取前若干条）、待办总数
- 掌握度偏低（≤3）的任务

最近 `CHAT_HISTORY_LIMIT`（默认 20）条消息作为多轮上下文回放；单用户最多保留
`CHAT_MESSAGE_CAP`（默认 200）条，超出后自动裁掉最旧的。

## 配置

| 环境变量 | 说明 |
|---|---|
| `LLM_CHAT_MODEL` | 对话用模型 |
| `CHAT_HISTORY_LIMIT` | 回放给模型的历史条数 |
| `CHAT_MESSAGE_CAP` | 单用户消息存储上限 |
| `RATE_LIMIT_CHAT` | 发送接口限流，默认 `20/minute` |

未配置 `LLM_API_KEY` 或调用失败时不会报错，而是返回基于数据的规则回复
（`fallback_reply`），并在消息上标记 `generated_by = "rules"`。

## 数据隔离

`chat_messages` 按 `user_id` 过滤，删除账号时随 `users` 级联删除。

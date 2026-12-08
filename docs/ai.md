# AI 智能推荐（ai-recommendation）

## 配置

| 环境变量 | 说明 |
|---|---|
| `LLM_BASE_URL` | OpenAI 兼容端点，如 `https://api.deepseek.com/v1` |
| `LLM_API_KEY` | 供应商密钥；为空时计划生成失败、推荐自动降级为规则 |
| `LLM_PLAN_MODEL` | 计划拆解用模型（建议旗舰/推理款） |
| `LLM_RECO_MODEL` | 每日推荐文案用模型（建议轻量款） |
| `LLM_CHAT_MODEL` | AI 对话用模型，见 `docs/chat.md` |
| `LLM_TIMEOUT_SECONDS` | 单次调用超时 |

适配层位于 `backend/app/services/llm.py`，底层用 `httpx` 调用 `/chat/completions`，要求模型返回 JSON。

## 提示词

- `PLAN_SYSTEM_PROMPT`：要求输出 `subjects` + `tasks` 结构，`phase` 仅限基础/强化/冲刺，`day_offset` 不超过距考试天数。
- `REASON_SYSTEM_PROMPT`：为给定任务输出 `{"reasons":[{"task_id":..,"reason":".."}]}`。

## 结构化与降级

- 计划草稿用 `PlanDraft`（Pydantic）校验；不合法则不落库并返回 `502`，前端可重试或手工创建。
- 每日推荐：确定性规则引擎计算优先级（逾期 > 今日 > 近期、低掌握度、阶段权重、跳过惩罚），LLM 只生成理由；LLM 失败时使用模板理由并标记 `generated_by = "rules"`。

## 每日预生成（夜间批处理）

```bash
# 为所有有考试的用户生成当日推荐
python -m app.cli nightly
# 仅用规则（无 LLM 密钥时同样安全）
python -m app.jobs.nightly
```

cron 示例（每天 03:00）：

```cron
0 3 * * * cd /app && /usr/local/bin/python -m app.cli nightly >> /var/log/ala-nightly.log 2>&1
```

推荐结果按 `(user_id, for_date)` 落库缓存；同一天重复请求不会重复实时调用模型。

## 成本控制

- 每人每天只生成一次并缓存；用夜间批处理而非请求时实时调用。
- 计划拆解低频，用强模型；每日文案高频，用轻量模型。
- 供应商按量计费，具体单价以 DeepSeek/Qwen 官网当期定价为准。

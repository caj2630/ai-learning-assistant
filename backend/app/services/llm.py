"""LLM adapter. Talks to any OpenAI-compatible endpoint (DeepSeek/Qwen/...)."""

import json

import httpx
from pydantic import ValidationError

from ..config import Settings, get_settings
from ..schemas import PlanDraft

PLAN_SYSTEM_PROMPT = """你是一名资深考试教练。根据考生的考试信息，拆解出科目、章节与分阶段学习任务。
只输出 JSON，不要输出多余文字。JSON 结构如下：
{
  "subjects": [{"name": "科目名", "chapters": [{"name": "章节名"}]}],
  "tasks": [
    {"subject": "科目名", "chapter": "章节名", "phase": "基础|强化|冲刺",
     "day_offset": 0, "title": "任务描述", "est_minutes": 30}
  ]
}
要求：任务覆盖所有科目；day_offset 从 0 开始且不超过距考试的天数；phase 只能是基础、强化或冲刺。"""

REASON_SYSTEM_PROMPT = """你是一名考试教练助手。给定今天日期与若干待办任务，为每个任务写一句不超过 40 字的中文推荐理由。
只输出 JSON：{"reasons": [{"task_id": 数字, "reason": "理由"}]}"""


class LLMError(RuntimeError):
    """Raised when the model is unavailable or returns unusable output."""


class LLMClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _chat_json(self, model: str, system: str, user: str) -> dict:
        if not self.settings.llm_api_key:
            raise LLMError("未配置 LLM API Key")
        url = self.settings.llm_base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        }
        try:
            response = httpx.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.settings.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.settings.llm_timeout_seconds,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            return json.loads(content)
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"LLM 调用失败：{exc}") from exc

    def generate_plan(self, exam_context: dict) -> PlanDraft:
        raw = self._chat_json(
            self.settings.llm_plan_model,
            PLAN_SYSTEM_PROMPT,
            json.dumps(exam_context, ensure_ascii=False),
        )
        try:
            return PlanDraft.model_validate(raw)
        except ValidationError as exc:
            raise LLMError(f"计划结构不合法：{exc}") from exc

    def generate_reasons(self, tasks: list[dict]) -> dict[int, str]:
        raw = self._chat_json(
            self.settings.llm_reco_model,
            REASON_SYSTEM_PROMPT,
            json.dumps({"tasks": tasks}, ensure_ascii=False),
        )
        reasons: dict[int, str] = {}
        for entry in raw.get("reasons", []) if isinstance(raw, dict) else []:
            if isinstance(entry, dict) and "task_id" in entry and "reason" in entry:
                try:
                    reasons[int(entry["task_id"])] = str(entry["reason"])[:200]
                except (TypeError, ValueError):
                    continue
        if not reasons:
            raise LLMError("模型未返回可用的推荐理由")
        return reasons


def get_llm_client() -> LLMClient:
    return LLMClient()

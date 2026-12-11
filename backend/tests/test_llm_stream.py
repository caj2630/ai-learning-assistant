"""Streaming protocol of the LLM adapter, exercised against a fake endpoint."""

import json

import httpx
import pytest

from app.config import Settings
from app.services.llm import LLMClient, LLMError


def sse_body(chunks: list[str | None]) -> str:
    """Build an OpenAI-style streaming body; ``None`` means a content-less chunk."""
    lines = []
    for chunk in chunks:
        if chunk is None:
            payload = '{"choices":[{"delta":{}}]}'
        else:
            payload = (
                '{"choices":[{"delta":{"content":'
                + json.dumps(chunk, ensure_ascii=False)
                + "}}]}"
            )
        lines.append(f"data: {payload}")
    lines.append("data: [DONE]")
    return "\n".join(lines) + "\n"


def make_client(
    monkeypatch, body: str, api_key: str = "sk-test", status: int = 200
) -> LLMClient:
    """An LLMClient wired to an in-process endpoint returning ``body``."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bearer {api_key}"
        return httpx.Response(status, text=body)

    transport = httpx.MockTransport(handler)
    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: original(*a, **{**kw, "transport": transport}),
    )
    return LLMClient(Settings(llm_api_key=api_key))


def test_stream_yields_only_content_chunks(monkeypatch):
    llm = make_client(monkeypatch, sse_body(["你好", None, "，", "同学"]))

    assert list(llm.chat_stream([], {"today": "2026-01-01"})) == ["你好", "，", "同学"]


def test_stream_stops_at_done(monkeypatch):
    body = sse_body(["第一段"]) + "data: {\"choices\":[{\"delta\":{\"content\":\"不该出现\"}}]}\n"
    llm = make_client(monkeypatch, body)

    assert list(llm.chat_stream([], {})) == ["第一段"]


def test_stream_ignores_malformed_lines(monkeypatch):
    body = (
        ": keep-alive comment\n"
        "data: not-json\n"
        "data: {\"choices\":[]}\n"
        + sse_body(["有效内容"])
    )
    llm = make_client(monkeypatch, body)

    assert list(llm.chat_stream([], {})) == ["有效内容"]


def test_stream_preserves_multibyte_across_chunks(monkeypatch):
    llm = make_client(monkeypatch, sse_body(["先给结论", "：", "优先补听力"]))

    assert "".join(llm.chat_stream([], {})) == "先给结论：优先补听力"


def test_stream_raises_before_yielding_when_key_missing():
    llm = LLMClient(Settings(llm_api_key=""))

    with pytest.raises(LLMError, match="未配置 LLM API Key"):
        next(iter(llm.chat_stream([], {})))


def test_stream_wraps_http_errors(monkeypatch):
    llm = make_client(monkeypatch, "boom", status=500)

    with pytest.raises(LLMError, match="LLM 调用失败"):
        list(llm.chat_stream([], {}))

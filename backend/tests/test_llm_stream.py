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


# --------------------------------------------------------------- token usage


def recording_client(monkeypatch, responses: list[httpx.Response]):
    """An LLMClient whose endpoint replies with ``responses`` in order.

    Returns the client and the list of request payloads it received.
    """
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return responses[min(len(sent) - 1, len(responses) - 1)]

    transport = httpx.MockTransport(handler)
    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *a, **kw: original(*a, **{**kw, "transport": transport}),
    )
    return LLMClient(Settings(llm_api_key="sk-test")), sent


USAGE_CHUNK = (
    'data: {"choices":[],"usage":{"prompt_tokens":120,"completion_tokens":45,'
    '"total_tokens":165}}\n'
)


def sse_body_with_usage(chunks: list[str]) -> str:
    """A stream whose usage chunk arrives before ``[DONE]``, as providers send it."""
    lines = []
    for chunk in chunks:
        lines.append(
            "data: " + json.dumps({"choices": [{"delta": {"content": chunk}}]})
        )
    lines.append(USAGE_CHUNK.rstrip("\n"))
    lines.append("data: [DONE]")
    return "\n".join(lines) + "\n"


def blocking_client(monkeypatch, body: str) -> LLMClient:
    """An LLMClient whose blocking call gets ``body`` back."""
    request = httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions")

    def post(*args, **kwargs) -> httpx.Response:
        return httpx.Response(200, text=body, request=request)

    monkeypatch.setattr(httpx, "post", post)
    return LLMClient(Settings(llm_api_key="sk-test"))


def test_stream_asks_for_usage_and_reads_the_final_chunk(monkeypatch):
    llm, sent = recording_client(
        monkeypatch, [httpx.Response(200, text=sse_body_with_usage(["你好"]))]
    )

    assert list(llm.chat_stream([], {})) == ["你好"]
    assert sent[0]["stream_options"] == {"include_usage": True}
    assert llm.last_usage is not None
    assert llm.last_usage.prompt_tokens == 120
    assert llm.last_usage.completion_tokens == 45
    assert llm.last_usage.total_tokens == 165


def test_stream_without_usage_leaves_it_unknown(monkeypatch):
    llm, _ = recording_client(monkeypatch, [httpx.Response(200, text=sse_body(["你好"]))])

    assert list(llm.chat_stream([], {})) == ["你好"]
    assert llm.last_usage is None


def test_stream_retries_without_stream_options_when_rejected(monkeypatch):
    llm, sent = recording_client(
        monkeypatch,
        [
            httpx.Response(400, text='{"error":"unknown field stream_options"}'),
            httpx.Response(200, text=sse_body(["仍然可用"])),
        ],
    )

    assert list(llm.chat_stream([], {})) == ["仍然可用"]
    assert "stream_options" in sent[0]
    assert "stream_options" not in sent[1]
    assert llm.last_usage is None


def test_stream_usage_is_not_carried_over_from_an_earlier_call(monkeypatch):
    llm, _ = recording_client(
        monkeypatch,
        [
            httpx.Response(200, text=sse_body_with_usage(["第一次"])),
            httpx.Response(200, text=sse_body(["第二次"])),
        ],
    )

    list(llm.chat_stream([], {}))
    assert llm.last_usage is not None

    list(llm.chat_stream([], {}))
    assert llm.last_usage is None


def test_blocking_chat_reads_usage(monkeypatch):
    body = json.dumps(
        {
            "choices": [{"message": {"content": "回答"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        }
    )
    llm = blocking_client(monkeypatch, body)

    assert llm.chat([], {}) == "回答"
    assert llm.last_usage is not None
    assert llm.last_usage.total_tokens == 14


def test_unusable_usage_values_are_ignored(monkeypatch):
    body = json.dumps(
        {
            "choices": [{"message": {"content": "回答"}}],
            "usage": {"prompt_tokens": "很多", "completion_tokens": -1},
        }
    )
    llm = blocking_client(monkeypatch, body)

    assert llm.chat([], {}) == "回答"
    assert llm.last_usage is None

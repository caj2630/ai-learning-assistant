"""Shared pytest fixtures. Environment must be set before importing the app."""

import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
os.environ.setdefault("RATE_LIMIT_AUTH", "5/minute")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("LLM_API_KEY", "")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.emailer import EmailSender, get_email_sender  # noqa: E402
from app.limiter import limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import (  # noqa: E402
    DraftChapter,
    DraftSubject,
    DraftTask,
    PlanDraft,
    PracticeDraft,
)
from app.services.knowledge import FTS_TABLE, ensure_schema, fts_enabled  # noqa: E402
from app.services.llm import LLMError, TokenUsage, get_llm_client  # noqa: E402


class RecordingEmailSender(EmailSender):
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, to: str, subject: str, text: str) -> None:
        self.sent.append({"to": to, "subject": subject, "text": text})


class FakeLLM:
    def __init__(self) -> None:
        self.fail = False
        self.fail_after = False
        self.gate = None
        # What the fake provider reports for the next call; set to None to
        # imitate a provider that sends no usage at all.
        self.usage = TokenUsage(
            prompt_tokens=120, completion_tokens=45, total_tokens=165
        )
        self.last_usage: TokenUsage | None = None
        self.chat_calls: list[dict] = []
        self.practice_calls: list[dict] = []
        self.practice = PracticeDraft(
            title="今日练习题",
            body="请完成今天的练习内容。",
            answer="参考答案",
            explanation="解析说明",
        )
        self.plan = PlanDraft(
            subjects=[DraftSubject(name="数学", chapters=[DraftChapter(name="第一章")])],
            tasks=[
                DraftTask(
                    subject="数学",
                    chapter="第一章",
                    phase="基础",
                    day_offset=0,
                    title="学习第一章",
                    est_minutes=30,
                )
            ],
        )

    def generate_plan(self, exam_context: dict) -> PlanDraft:
        if self.fail:
            raise LLMError("模拟失败")
        return self.plan

    def generate_practice(self, context: dict, references: str = "") -> PracticeDraft:
        if self.fail:
            raise LLMError("模拟失败")
        self.practice_calls.append({"context": context, "references": references})
        return self.practice

    def generate_reasons(self, tasks: list[dict]) -> dict[int, str]:
        if self.fail:
            raise LLMError("模拟失败")
        return {int(t["task_id"]): "按计划推进即可" for t in tasks}

    def chat(self, history: list[dict], context: dict, references: str = "") -> str:
        if self.fail:
            raise LLMError("模拟失败")
        self.chat_calls.append(
            {"history": history, "context": context, "references": references}
        )
        self.last_usage = self.usage
        return f"已收到 {len(history)} 条上下文"

    def chat_stream(self, history: list[dict], context: dict, references: str = ""):
        """Emit the reply in two chunks.

        ``fail_after`` simulates a mid-stream break; ``gate`` (a threading.Event)
        lets a test hold the stream open after the first chunk.
        """
        if self.fail:
            raise LLMError("模拟失败")
        self.chat_calls.append(
            {"history": history, "context": context, "references": references}
        )
        self.last_usage = None
        yield "已收到 "
        if self.fail_after:
            raise LLMError("模拟流中断")
        if self.gate is not None:
            self.gate.wait(timeout=5)
        yield f"{len(history)} 条上下文"
        # Usage arrives with the last chunk, exactly like a real stream.
        self.last_usage = self.usage


class BoomLLM(FakeLLM):
    def generate_plan(self, exam_context: dict) -> PlanDraft:
        raise LLMError("模拟失败")

    def generate_practice(self, context: dict, references: str = "") -> PracticeDraft:
        raise LLMError("模拟失败")

    def generate_reasons(self, tasks: list[dict]) -> dict[int, str]:
        raise LLMError("模拟失败")

    def chat(self, history: list[dict], context: dict, references: str = "") -> str:
        raise LLMError("模拟失败")

    def chat_stream(self, history: list[dict], context: dict, references: str = ""):
        raise LLMError("模拟失败")
        yield  # pragma: no cover - makes this a generator


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    # The FTS5 index is a virtual table, so drop_all leaves it (and its rows)
    # behind; recreate it and empty it to keep tests isolated.
    ensure_schema(engine)
    if fts_enabled():
        with engine.begin() as connection:
            connection.exec_driver_sql(f"DELETE FROM {FTS_TABLE}")
    reset = getattr(limiter, "reset", None)
    if callable(reset):
        reset()
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def email_recorder():
    sender = RecordingEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture
def fake_llm():
    holder = {"client": FakeLLM()}
    app.dependency_overrides[get_llm_client] = lambda: holder["client"]
    yield holder
    app.dependency_overrides.pop(get_llm_client, None)

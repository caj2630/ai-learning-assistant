"""Daily practice: source fetching, goal-driven generation, API and job."""

from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.db import SessionLocal
from app.jobs.daily_practice import run_daily_practice
from app.models import DailyContent, DailyPractice, Exam, Subject, User
from app.schemas import PracticeDraft
from app.services import daily
from app.services.knowledge import create_document
from app.services.llm import LLMClient, LLMError
from tests.utils import (
    create_exam,
    create_subject,
    register,
    today_local,
)

FIXTURES = Path(__file__).parent / "fixtures" / "daily"


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _response(url: str, status: int = 200, **kwargs) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", url), **kwargs)


def make_fake_get(calls: list[str] | None = None, *, config_status: int = 200):
    """A stand-in for ``httpx.get`` serving the local fixtures."""

    def fake_get(url: str, **kwargs) -> httpx.Response:
        if calls is not None:
            calls.append(url)
        if url.endswith("/contents/exercises/practice"):
            return _response(
                url,
                json=[{"name": "two-fer"}, {"name": "alpha"}, {"name": "beta"}],
            )
        if url.endswith("/.docs/instructions.md"):
            return _response(url, text=_fixture("instructions.md"))
        if url.endswith("/.meta/config.json"):
            if config_status != 200:
                return _response(url, status=config_status, text="not found")
            return _response(url, text=_fixture(".meta/config.json"))
        return _response(url, status=404, text="not found")

    return fake_get


class StubLLM:
    def __init__(self, draft: PracticeDraft | None = None) -> None:
        self.draft = draft or PracticeDraft(
            title="阅读理解练习",
            body="请阅读短文并回答主旨题。",
            answer="A",
            explanation="首段点明主旨，故选 A。",
            subject_name="阅读",
        )
        self.calls: list[dict] = []
        self.fail = False

    def generate_practice(self, context: dict, references: str = "") -> PracticeDraft:
        if self.fail:
            raise LLMError("模拟失败")
        self.calls.append({"context": context, "references": references})
        return self.draft


def _user(db, email: str = "u@example.com") -> User:
    user = User(email=email, password_hash="x")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _exam(
    db,
    user: User,
    name: str,
    exam_date: date,
    daily_minutes: int = 60,
) -> Exam:
    exam = Exam(
        user_id=user.id,
        name=name,
        exam_date=exam_date,
        daily_minutes=daily_minutes,
    )
    db.add(exam)
    db.commit()
    db.refresh(exam)
    return exam


# ---------------------------------------------------------------------------
# Source fetching and normalisation (daily_contents cache)
# ---------------------------------------------------------------------------
def test_pick_for_date_is_deterministic():
    slugs = ["beta", "alpha", "two-fer"]
    day = date(2026, 12, 15)
    chosen = daily.pick_for_date(slugs, day)
    assert daily.pick_for_date(["two-fer", "beta", "alpha"], day) == chosen
    assert chosen == sorted(slugs)[day.toordinal() % len(slugs)]


def test_pick_for_date_rejects_empty():
    with pytest.raises(ValueError):
        daily.pick_for_date([], date(2026, 12, 15))


def test_normalize_body_strips_markdown():
    text = daily.normalize_body(_fixture("instructions.md"))
    assert not any(line.startswith("#") for line in text.splitlines())
    assert "```" not in text
    assert "~~~~" not in text
    assert "**" not in text
    assert "Alice | One for Alice, one for me." in text
    assert 'def two_fer(name="you"):' in text
    assert "_keep_" in text
    assert "This is an important note." in text
    assert "Remember to handle empty names gracefully." in text


def test_extract_title_removes_leading_heading_from_body():
    title, body = daily.extract_title_and_body(_fixture("instructions.md"), "two-fer")
    assert title == "Two Fer"
    assert not body.startswith("Two Fer")
    assert body.startswith("Given a name")


def test_extract_title_uses_slug_for_generic_instructions_heading():
    markdown = "# Instructions\n\nA rational number is a quotient.\n"
    title, body = daily.extract_title_and_body(markdown, "rational-numbers")
    assert title == "Rational Numbers"
    assert body == "A rational number is a quotient."


def test_ensure_daily_content_saves_and_is_idempotent(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(daily.httpx, "get", make_fake_get(calls))
    day = date(2026, 12, 15)
    expected_slug = daily.pick_for_date(["two-fer", "alpha", "beta"], day)
    with SessionLocal() as db:
        first = daily.ensure_daily_content(db, day)
        assert first is not None
        assert first.track == "python"
        assert first.slug == expected_slug
        assert first.title == expected_slug.replace("-", " ").title()
        assert first.source_name == "Exercism"
        assert first.license == "MIT"
        assert first.source_url.endswith(expected_slug)
        assert first.meta["blurb"] == "Create a sentence about sharing cookies."
        fetched = len(calls)

        again = daily.ensure_daily_content(db, day)
        assert again is not None and again.id == first.id
        assert len(calls) == fetched
        assert db.scalar(select(func.count(DailyContent.id))) == 1


def test_ensure_does_not_overwrite_existing(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(daily.httpx, "get", make_fake_get(calls))
    day = date(2026, 12, 16)
    with SessionLocal() as db:
        db.add(
            DailyContent(
                track="python",
                for_date=day,
                slug="kept",
                title="已存在",
                body="原文",
                meta={},
                source_name="Exercism",
                source_url="https://example.test",
                license="MIT",
            )
        )
        db.commit()
        result = daily.ensure_daily_content(db, day)
        assert result is not None
        assert result.title == "已存在"
        assert calls == []


def test_fetch_failure_writes_nothing(monkeypatch):
    def fail(url: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectError("boom", request=httpx.Request("GET", url))

    monkeypatch.setattr(daily.httpx, "get", fail)
    with SessionLocal() as db:
        assert daily.ensure_daily_content(db, date(2026, 12, 17)) is None
        assert db.scalar(select(func.count(DailyContent.id))) == 0


def test_non_200_response_writes_nothing(monkeypatch):
    def fail(url: str, **kwargs) -> httpx.Response:
        return _response(url, status=500, text="server error")

    monkeypatch.setattr(daily.httpx, "get", fail)
    with SessionLocal() as db:
        assert daily.ensure_daily_content(db, date(2026, 12, 17)) is None
        assert db.scalar(select(func.count(DailyContent.id))) == 0


def test_missing_optional_metadata_still_saves(monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get(config_status=404))
    with SessionLocal() as db:
        content = daily.ensure_daily_content(db, date(2026, 12, 18))
        assert content is not None
        assert content.meta == {}
        assert content.body


def test_backfill_selects_the_same_exercise_for_a_date(monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get())
    day = date(2026, 12, 19)
    expected = daily.pick_for_date(["two-fer", "alpha", "beta"], day)
    with SessionLocal() as db:
        first = daily.ensure_daily_content(db, day)
        assert first is not None and first.slug == expected
        second = daily.ensure_daily_content(db, day)
        assert second is not None and second.slug == expected and second.id == first.id


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def test_daily_practice_settings_defaults_and_override(monkeypatch):
    names = (
        "DAILY_PRACTICE_AT_UTC",
        "DAILY_PRACTICE_REPO",
        "DAILY_PRACTICE_MAX_GOALS",
        "LLM_PRACTICE_MODEL",
        "GITHUB_TOKEN",
    )
    for name in names:
        monkeypatch.delenv(name, raising=False)
    settings = Settings()
    assert settings.daily_practice_at_utc == "16:05"
    assert settings.daily_practice_repo == "exercism/python"
    assert settings.daily_practice_max_goals == 3
    assert settings.llm_practice_model == "deepseek-chat"
    assert settings.github_token == ""
    assert settings.enable_scheduler is False

    monkeypatch.setenv("DAILY_PRACTICE_AT_UTC", "16:30")
    monkeypatch.setenv("DAILY_PRACTICE_REPO", "someone/python")
    monkeypatch.setenv("DAILY_PRACTICE_MAX_GOALS", "2")
    monkeypatch.setenv("LLM_PRACTICE_MODEL", "custom-model")
    overridden = Settings()
    assert overridden.daily_practice_at_utc == "16:30"
    assert overridden.daily_practice_repo == "someone/python"
    assert overridden.daily_practice_max_goals == 2
    assert overridden.llm_practice_model == "custom-model"


# ---------------------------------------------------------------------------
# Goal selection and mixed supply
# ---------------------------------------------------------------------------
def test_active_goals_orders_caps_and_skips_expired():
    today = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        other = _user(db, "other@example.com")
        _exam(db, user, "最远", today + timedelta(days=30))
        _exam(db, user, "最近", today + timedelta(days=5))
        _exam(db, user, "中间", today + timedelta(days=10))
        _exam(db, user, "次远", today + timedelta(days=20))
        _exam(db, user, "过期", today - timedelta(days=1))
        _exam(db, other, "别人的", today + timedelta(days=1))

        goals = daily.active_goals(db, user, today)
        assert [g.name for g in goals] == ["最近", "中间", "次远"]
        assert [g.name for g in daily.active_goals(db, user, today, limit=2)] == [
            "最近",
            "中间",
        ]
        assert daily.active_goals(db, user, today, limit=0) == []
        assert daily.active_goals(db, _user(db, "empty@example.com"), today) == []


def test_match_source_is_case_insensitive():
    assert daily.match_source(Exam(name="Python 二级")) == "python"
    assert daily.match_source(Exam(name="python基础")) == "python"
    assert daily.match_source(Exam(name="英语四级")) is None


def test_ensure_daily_practice_python_uses_source_without_llm(monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get())
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        exam = _exam(db, user, "Python 二级", day + timedelta(days=10))
        llm = StubLLM()
        practice = daily.ensure_daily_practice(db, user, exam, day, llm)
        assert practice is not None
        assert practice.generated_by == "source"
        assert practice.source_name == "Exercism"
        assert practice.license == "MIT"
        assert practice.source_url is not None
        assert practice.answer is None and practice.explanation is None
        assert practice.meta["slug"] == daily.pick_for_date(
            ["two-fer", "alpha", "beta"], day
        )
        assert llm.calls == []


def test_ensure_daily_practice_llm_uses_knowledge_and_matches_subject():
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        exam = _exam(db, user, "英语四级", day + timedelta(days=10))
        subject = Subject(exam_id=exam.id, name="阅读", position=0)
        db.add(subject)
        db.commit()
        db.refresh(subject)
        create_document(
            db,
            user,
            title="英语四级备考讲义",
            body="英语四级阅读主旨题解题技巧：抓住首段和末段的主题句，再结合全文概括。",
            source_type="paste",
        )
        llm = StubLLM()
        practice = daily.ensure_daily_practice(db, user, exam, day, llm)
        assert practice is not None
        assert practice.generated_by == "llm"
        assert practice.title == "阅读理解练习"
        assert practice.answer == "A"
        assert practice.explanation
        assert practice.subject_id == subject.id
        assert practice.subject_name == "阅读"
        assert practice.meta["references"]
        assert len(llm.calls) == 1
        sent = llm.calls[0]
        assert sent["context"]["goal"]["name"] == "英语四级"
        assert sent["context"]["goal"]["days_left"] == 10
        assert sent["context"]["subjects"] == [{"name": "阅读", "chapters": []}]
        assert "英语四级备考讲义" in sent["references"]


def test_ensure_daily_practice_llm_caches_and_is_idempotent():
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        exam = _exam(db, user, "英语四级", day + timedelta(days=10))
        llm = StubLLM()
        first = daily.ensure_daily_practice(db, user, exam, day, llm)
        assert first is not None
        second = daily.ensure_daily_practice(db, user, exam, day, llm)
        assert second is not None and second.id == first.id
        assert len(llm.calls) == 1
        assert db.scalar(select(func.count(DailyPractice.id))) == 1


def test_llm_failure_degrades_only_that_goal(monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get())
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        english = _exam(db, user, "英语四级", day + timedelta(days=10))
        python = _exam(db, user, "Python 二级", day + timedelta(days=20))
        llm = StubLLM()
        llm.fail = True
        results = daily.ensure_daily_practices(db, user, day, llm)
        by_name = {exam.name: practice for exam, practice in results}
        assert by_name["英语四级"] is None
        assert by_name["Python 二级"] is not None
        assert len(llm.calls) == 0
        assert daily.get_daily_practice(db, user.id, english.id, day) is None
        assert daily.get_daily_practice(db, user.id, python.id, day) is not None


def test_source_failure_falls_back_to_llm(monkeypatch):
    def fail(url: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectError("boom", request=httpx.Request("GET", url))

    monkeypatch.setattr(daily.httpx, "get", fail)
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        exam = _exam(db, user, "Python 二级", day + timedelta(days=10))
        llm = StubLLM()
        practice = daily.ensure_daily_practice(db, user, exam, day, llm)
        assert practice is not None
        assert practice.generated_by == "llm"
        assert len(llm.calls) == 1


def test_llm_generate_practice_rejects_invalid_payload(monkeypatch):
    client = LLMClient()
    monkeypatch.setattr(client, "_chat_json", lambda *args, **kwargs: {"title": "缺字段"})
    with pytest.raises(LLMError):
        client.generate_practice({"goal": {}})


def test_invalid_llm_draft_writes_no_row(monkeypatch):
    client = LLMClient()
    monkeypatch.setattr(client, "_chat_json", lambda *args, **kwargs: {"title": "缺字段"})
    day = date(2026, 12, 15)
    with SessionLocal() as db:
        user = _user(db)
        exam = _exam(db, user, "英语四级", day + timedelta(days=10))
        assert daily.ensure_daily_practice(db, user, exam, day, client) is None
        assert db.scalar(select(func.count(DailyPractice.id))) == 0


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def test_daily_practice_requires_auth(client):
    response = client.get("/api/daily/practice")
    assert response.status_code == 401


def test_daily_practice_without_goals_returns_empty_list(client, fake_llm):
    register(client)
    response = client.get("/api/daily/practice")
    assert response.status_code == 200
    body = response.json()
    assert body["date"] == today_local().isoformat()
    assert body["goals"] == []
    assert fake_llm["client"].practice_calls == []


def test_daily_practice_returns_mixed_goals_in_exam_date_order(client, fake_llm, monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get())
    register(client)
    english = create_exam(client, name="英语四级", days_ahead=30, daily_minutes=90)
    subject = create_subject(client, english["id"], name="阅读")
    python_goal = create_exam(client, name="Python 二级", days_ahead=10, daily_minutes=60)
    fake_llm["client"].practice = PracticeDraft(
        title="阅读理解练习",
        body="请阅读短文并回答主旨题。",
        answer="A",
        explanation="首段点明主旨。",
        subject_name="阅读",
    )

    response = client.get("/api/daily/practice")
    assert response.status_code == 200
    body = response.json()
    assert body["date"] == today_local().isoformat()
    goals = body["goals"]
    assert [g["goal_name"] for g in goals] == ["Python 二级", "英语四级"]
    assert goals[0]["exam_id"] == python_goal["id"]
    assert goals[0]["days_left"] == 10
    assert goals[0]["practice"]["generated_by"] == "source"
    assert goals[0]["practice"]["source_name"] == "Exercism"
    assert goals[0]["practice"]["license"] == "MIT"
    assert goals[0]["practice"]["answer"] is None

    assert goals[1]["exam_id"] == english["id"]
    assert goals[1]["days_left"] == 30
    practice = goals[1]["practice"]
    assert practice["generated_by"] == "llm"
    assert practice["title"] == "阅读理解练习"
    assert practice["answer"] == "A"
    assert practice["explanation"]
    assert practice["subject_id"] == subject["id"]
    assert practice["subject_name"] == "阅读"
    assert fake_llm["client"].practice_calls

    again = client.get("/api/daily/practice")
    assert again.status_code == 200
    assert len(fake_llm["client"].practice_calls) == 1
    assert [g["practice"]["title"] for g in again.json()["goals"]] == [
        goals[0]["practice"]["title"],
        goals[1]["practice"]["title"],
    ]


def test_daily_practice_marks_unavailable_goal_as_null(client, fake_llm):
    register(client)
    create_exam(client, name="英语四级", days_ahead=30)
    fake_llm["client"].fail = True
    response = client.get("/api/daily/practice")
    assert response.status_code == 200
    goals = response.json()["goals"]
    assert len(goals) == 1
    assert goals[0]["goal_name"] == "英语四级"
    assert goals[0]["practice"] is None


# ---------------------------------------------------------------------------
# Job and scheduler loop
# ---------------------------------------------------------------------------
def test_run_daily_practice_generates_for_all_users_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(daily.httpx, "get", make_fake_get())
    day = date(2026, 12, 20)
    with SessionLocal() as db:
        user_a = _user(db, "a@example.com")
        _exam(db, user_a, "Python 二级", day + timedelta(days=10))
        user_b = _user(db, "b@example.com")
        _exam(db, user_b, "英语四级", day + timedelta(days=5))
        _exam(db, user_b, "过期", day - timedelta(days=1))
        llm = StubLLM()
        assert run_daily_practice(target_date=day, db=db, llm=llm) == 2
        assert len(llm.calls) == 1
        assert run_daily_practice(target_date=day, db=db, llm=llm) == 2
        assert len(llm.calls) == 1
        assert db.scalar(select(func.count(DailyPractice.id))) == 2


def test_run_daily_practice_reports_failure_without_raising(monkeypatch):
    def fail(url: str, **kwargs) -> httpx.Response:
        raise httpx.ConnectError("boom", request=httpx.Request("GET", url))

    monkeypatch.setattr(daily.httpx, "get", fail)
    day = date(2026, 12, 21)
    with SessionLocal() as db:
        user = _user(db)
        _exam(db, user, "Python 二级", day + timedelta(days=10))
        _exam(db, user, "英语四级", day + timedelta(days=20))
        llm = StubLLM()
        llm.fail = True
        assert run_daily_practice(target_date=day, db=db, llm=llm) == 0
        assert db.scalar(select(func.count(DailyPractice.id))) == 0


def test_daily_practice_loop_survives_job_errors(monkeypatch, caplog):
    import asyncio

    from app import main

    sleeps = {"count": 0}

    async def fake_sleep(delay: float) -> None:
        sleeps["count"] += 1
        if sleeps["count"] >= 2:
            raise asyncio.CancelledError

    async def failing_to_thread(func, *args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(main.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(main.asyncio, "to_thread", failing_to_thread)
    with caplog.at_level("ERROR", logger="app.daily_practice"):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(main._daily_practice_loop())
    assert sleeps["count"] == 2
    assert "daily practice job failed" in caplog.text

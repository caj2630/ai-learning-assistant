from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.jobs.nightly import run_nightly
from app.models import PlanTask, Recommendation, User
from app.services.llm import LLMError
from app.services.recommender import score_task
from tests.utils import (
    create_chapter,
    create_exam,
    create_subject,
    create_task,
    register,
    today_local,
)


class BoomLLM:
    def generate_plan(self, exam_context):
        raise LLMError("模拟失败")

    def generate_reasons(self, tasks):
        raise LLMError("模拟失败")


def _setup(client, scheduled_date=None):
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])
    task = create_task(
        client,
        exam["id"],
        subject_id=subject["id"],
        chapter_id=chapter["id"],
        scheduled_date=scheduled_date,
    )
    return exam, task


def test_recommendation_prioritizes_overdue_then_today(client):
    register(client)
    today = today_local()
    _e1, future = _setup(client, scheduled_date=today + timedelta(days=5))
    _e2, overdue = _setup(client, scheduled_date=today - timedelta(days=1))
    _e3, due_today = _setup(client, scheduled_date=today)

    response = client.get("/api/recommendations/today")
    assert response.status_code == 200
    body = response.json()
    ids = [item["task_id"] for item in body["items"]]
    assert ids[0] == overdue["id"]
    assert ids.index(due_today["id"]) < ids.index(future["id"])
    assert body["generated_by"] == "rules"


def test_skip_lowers_task_score():
    today = today_local()
    base = PlanTask(
        exam_id=1,
        phase="基础",
        scheduled_date=today,
        title="t",
        est_minutes=30,
        position=0,
        skip_count=0,
    )
    skipped = PlanTask(
        exam_id=1,
        phase="基础",
        scheduled_date=today,
        title="t",
        est_minutes=30,
        position=0,
        skip_count=1,
    )
    assert score_task(skipped, today, None) < score_task(base, today, None)


def test_adopt_and_skip(client):
    register(client)
    today = today_local()
    exam, task = _setup(client, scheduled_date=today + timedelta(days=3))
    rec = client.get("/api/recommendations/today").json()

    adopted = client.post(
        f"/api/recommendations/{rec['id']}/adopt", json={"task_id": task["id"]}
    )
    assert adopted.status_code == 200
    tasks = {
        t["id"]: t for t in client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"]
    }
    assert tasks[task["id"]]["scheduled_date"] == today.isoformat()

    skipped = client.post(
        f"/api/recommendations/{rec['id']}/skip", json={"task_id": task["id"]}
    )
    assert skipped.status_code == 200
    tasks = {
        t["id"]: t for t in client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"]
    }
    assert tasks[task["id"]]["skip_count"] == 1
    item = [i for i in skipped.json()["items"] if i["task_id"] == task["id"]][0]
    assert item["status"] == "skipped"


def test_today_recommendation_is_cached(client, fake_llm):
    register(client)
    _setup(client)

    calls = {"reasons": 0}
    original = fake_llm["client"].generate_reasons

    def counting(tasks):
        calls["reasons"] += 1
        return original(tasks)

    fake_llm["client"].generate_reasons = counting

    first = client.get("/api/recommendations/today").json()
    second = client.get("/api/recommendations/today").json()
    assert first["id"] == second["id"]
    assert calls["reasons"] == 1


def test_nightly_falls_back_to_rules(client):
    register(client)
    _setup(client)
    target = today_local() + timedelta(days=1)

    db = SessionLocal()
    try:
        user = db.scalar(select(User))
        processed = run_nightly(
            use_llm=True, target_date=target, llm=BoomLLM(), db=db
        )
        assert processed == 1
        rec = db.scalar(
            select(Recommendation).where(
                Recommendation.user_id == user.id, Recommendation.for_date == target
            )
        )
        assert rec is not None
        assert rec.payload["generated_by"] == "rules"
        assert len(rec.payload["items"]) == 1
    finally:
        db.close()

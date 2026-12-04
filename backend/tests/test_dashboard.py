from datetime import timedelta

from app.services.stats import compute_streak
from tests.utils import (
    create_chapter,
    create_exam,
    create_subject,
    create_task,
    register,
    today_local,
)


def test_compute_streak_boundaries():
    today = today_local()
    assert compute_streak(set(), today) == 0
    assert compute_streak({today, today - timedelta(days=1)}, today) == 2
    assert compute_streak({today - timedelta(days=1)}, today) == 1
    assert compute_streak({today - timedelta(days=2)}, today) == 0


def test_dashboard_streak_and_trend(client):
    register(client)
    today = today_local()
    client.post(
        "/api/logs",
        json={
            "log_date": today.isoformat(),
            "completed": True,
            "duration_minutes": 30,
        },
    )
    client.post(
        "/api/logs",
        json={
            "log_date": (today - timedelta(days=1)).isoformat(),
            "completed": True,
            "duration_minutes": 20,
        },
    )

    data = client.get("/api/dashboard/summary").json()
    assert data["streak_days"] >= 2
    assert len(data["trend"]) == 7
    assert data["total_minutes"] >= 50
    assert data["week_minutes"] >= 0


def test_completion_rate_and_subject_progress(client):
    register(client)
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])
    first = create_task(
        client,
        exam["id"],
        subject_id=subject["id"],
        chapter_id=chapter["id"],
        title="t1",
    )
    create_task(
        client,
        exam["id"],
        subject_id=subject["id"],
        chapter_id=chapter["id"],
        title="t2",
    )
    client.post("/api/logs", json={"task_id": first["id"], "completed": True})

    data = client.get("/api/dashboard/summary").json()
    assert data["completion_rate"] == 0.5
    assert data["subjects"][0]["total"] == 2
    assert data["subjects"][0]["completed"] == 1

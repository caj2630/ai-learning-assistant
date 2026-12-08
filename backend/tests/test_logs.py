from datetime import timedelta

from tests.utils import (
    create_chapter,
    create_exam,
    create_subject,
    create_task,
    register,
    today_local,
)


def _setup_task(client):
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])
    task = create_task(
        client, exam["id"], subject_id=subject["id"], chapter_id=chapter["id"]
    )
    return exam, task


def test_checkin_toggle(client):
    register(client)
    exam, task = _setup_task(client)

    checked = client.post("/api/logs", json={"task_id": task["id"], "completed": True})
    assert checked.status_code == 200
    assert checked.json()["completed"] is True

    tasks = {
        t["id"]: t for t in client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"]
    }
    assert tasks[task["id"]]["status"] == "done"
    assert client.get("/api/logs/checkin").json()["checked_in"] is True

    unchecked = client.post(
        "/api/logs", json={"task_id": task["id"], "completed": False}
    )
    assert unchecked.json()["completed"] is False
    tasks = {
        t["id"]: t for t in client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"]
    }
    assert tasks[task["id"]]["status"] == "pending"
    assert client.get("/api/logs/checkin").json()["checked_in"] is False


def test_validation_bounds(client):
    register(client)
    assert client.post("/api/logs", json={"duration_minutes": -5}).status_code == 422
    assert client.post("/api/logs", json={"duration_minutes": 2000}).status_code == 422
    assert client.post("/api/logs", json={"mastery": 0}).status_code == 422
    assert client.post("/api/logs", json={"mastery": 6}).status_code == 422
    assert (
        client.post(
            "/api/logs", json={"duration_minutes": 30, "mastery": 3}
        ).status_code
        == 200
    )


def test_history_range_and_timezone(client):
    register(client)
    today = today_local()
    older = today - timedelta(days=3)

    client.post(
        "/api/logs",
        json={
            "log_date": older.isoformat(),
            "completed": True,
            "duration_minutes": 5,
        },
    )
    created = client.post(
        "/api/logs", json={"completed": True, "duration_minutes": 10}
    )
    assert created.json()["log_date"] == today.isoformat()

    ranged = client.get(
        f"/api/logs?from={today.isoformat()}&to={today.isoformat()}"
    ).json()
    assert ranged
    assert all(entry["log_date"] == today.isoformat() for entry in ranged)
    assert any(entry["duration_minutes"] == 10 for entry in ranged)
    assert older.isoformat() not in {entry["log_date"] for entry in ranged}


def test_logs_expose_task_title(client):
    register(client)
    _exam, task = _setup_task(client)

    created = client.post(
        "/api/logs", json={"task_id": task["id"], "completed": True}
    )
    assert created.status_code == 200
    assert created.json()["task_title"] == task["title"]

    listed = client.get("/api/logs").json()
    entry = next(item for item in listed if item["task_id"] == task["id"])
    assert entry["task_title"] == task["title"]


def test_logs_without_task_have_no_title(client):
    register(client)
    created = client.post("/api/logs", json={"duration_minutes": 15})
    assert created.status_code == 200
    assert created.json()["task_title"] is None


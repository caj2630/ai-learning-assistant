from datetime import timedelta

from tests.utils import (
    create_chapter,
    create_exam,
    create_subject,
    create_task,
    register,
    today_local,
)


def test_create_exam_and_reject_past(client):
    register(client)
    exam = create_exam(client)
    assert exam["name"] == "四级"

    past = (today_local() - timedelta(days=1)).isoformat()
    bad = client.post(
        "/api/exams", json={"name": "x", "exam_date": past, "daily_minutes": 60}
    )
    assert bad.status_code == 422


def test_subject_chapter_crud(client):
    register(client)
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])

    detail = client.get(f"/api/exams/{exam['id']}").json()
    assert detail["subjects"][0]["chapters"][0]["name"] == "第一章"

    updated = client.put(f"/api/chapters/{chapter['id']}", json={"name": "第二章"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "第二章"
    assert client.delete(f"/api/chapters/{chapter['id']}").status_code == 204


def test_delete_referenced_chapter_requires_confirm(client):
    register(client)
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])
    task = create_task(
        client, exam["id"], subject_id=subject["id"], chapter_id=chapter["id"]
    )

    conflict = client.delete(f"/api/chapters/{chapter['id']}")
    assert conflict.status_code == 409
    assert "计划任务" in conflict.json()["detail"]

    assert (
        client.delete(f"/api/chapters/{chapter['id']}?confirm=true").status_code == 204
    )
    # spec：确认后一并移除引用该章节的计划任务
    plan = client.get(f"/api/exams/{exam['id']}/plan").json()
    assert task["id"] not in {t["id"] for t in plan["tasks"]}


def test_plan_task_edit_reads_back(client):
    register(client)
    exam = create_exam(client)
    task = create_task(client, exam["id"], title="旧标题")

    updated = client.put(f"/api/plan/tasks/{task['id']}", json={"title": "新标题"})
    assert updated.status_code == 200
    plan = client.get(f"/api/exams/{exam['id']}/plan").json()
    assert plan["tasks"][0]["title"] == "新标题"


def test_reschedule_preview_and_apply(client):
    register(client)
    exam = create_exam(client, daily_minutes=60)
    today = today_local()
    done = create_task(
        client, exam["id"], title="已完成", scheduled_date=today, est_minutes=60
    )
    second = create_task(
        client, exam["id"], title="任务2", scheduled_date=today, est_minutes=60
    )
    third = create_task(
        client, exam["id"], title="任务3", scheduled_date=today, est_minutes=60
    )
    client.post("/api/logs", json={"task_id": done["id"], "completed": True})

    preview = client.post(f"/api/exams/{exam['id']}/plan/reschedule")
    assert preview.status_code == 200
    changes = {c["task_id"]: c["scheduled_date"] for c in preview.json()["changes"]}
    assert done["id"] not in changes  # completed work is not rescheduled
    assert changes[second["id"]] == today.isoformat()
    assert changes[third["id"]] == (today + timedelta(days=1)).isoformat()

    applied = client.post(f"/api/exams/{exam['id']}/plan/reschedule?confirm=true")
    assert applied.status_code == 200
    tasks = {
        t["id"]: t
        for t in client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"]
    }
    assert tasks[done["id"]]["status"] == "done"
    assert tasks[done["id"]]["scheduled_date"] == today.isoformat()
    assert tasks[third["id"]]["scheduled_date"] == (
        today + timedelta(days=1)
    ).isoformat()


def test_generate_plan_with_fake_llm(client, fake_llm):
    register(client)
    exam = create_exam(client)

    generated = client.post(f"/api/exams/{exam['id']}/plan/generate")
    assert generated.status_code == 200
    draft = generated.json()["draft"]
    assert draft["subjects"][0]["name"] == "数学"

    applied = client.post(f"/api/exams/{exam['id']}/plan/apply", json=draft)
    assert applied.status_code == 200
    assert len(applied.json()["tasks"]) == 1


def test_generate_plan_failure_does_not_save(client, fake_llm):
    register(client)
    exam = create_exam(client)
    fake_llm["client"].fail = True

    assert client.post(f"/api/exams/{exam['id']}/plan/generate").status_code == 502
    assert client.get(f"/api/exams/{exam['id']}/plan").json()["tasks"] == []

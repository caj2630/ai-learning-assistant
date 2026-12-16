"""跨租户归属边界：计划任务不得引用其他考试/用户的科目与章节。

这些测试描述期望行为。写实现前它们应当全部失败。
"""

from app.db import SessionLocal
from app.models import PlanTask
from tests.utils import (
    create_chapter,
    create_exam,
    create_subject,
    login,
    register,
    today_local,
)


def _task_payload(**overrides) -> dict:
    payload = {
        "scheduled_date": today_local().isoformat(),
        "title": "任务",
        "est_minutes": 30,
    }
    payload.update(overrides)
    return payload


def test_create_task_rejects_chapter_from_another_users_exam(client):
    register(client, "a@example.com")
    exam_a = create_exam(client)
    subject_a = create_subject(client, exam_a["id"])
    chapter_a = create_chapter(client, subject_a["id"])
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    exam_b = create_exam(client, name="B 的考试")

    response = client.post(
        f"/api/exams/{exam_b['id']}/plan/tasks",
        json=_task_payload(chapter_id=chapter_a["id"]),
    )
    assert response.status_code == 422


def test_create_task_rejects_chapter_not_under_given_subject(client):
    register(client)
    exam = create_exam(client)
    subject_x = create_subject(client, exam["id"], name="数学")
    subject_y = create_subject(client, exam["id"], name="英语")
    chapter_y = create_chapter(client, subject_y["id"])

    response = client.post(
        f"/api/exams/{exam['id']}/plan/tasks",
        json=_task_payload(subject_id=subject_x["id"], chapter_id=chapter_y["id"]),
    )
    assert response.status_code == 422


def test_update_task_rejects_subject_from_another_users_exam(client):
    register(client, "a@example.com")
    exam_a = create_exam(client)
    subject_a = create_subject(client, exam_a["id"])
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    exam_b = create_exam(client, name="B 的考试")
    task = client.post(
        f"/api/exams/{exam_b['id']}/plan/tasks", json=_task_payload()
    ).json()

    response = client.put(
        f"/api/plan/tasks/{task['id']}", json={"subject_id": subject_a["id"]}
    )
    assert response.status_code == 422


def test_update_task_rejects_chapter_from_another_users_exam(client):
    register(client, "a@example.com")
    exam_a = create_exam(client)
    subject_a = create_subject(client, exam_a["id"])
    chapter_a = create_chapter(client, subject_a["id"])
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    exam_b = create_exam(client, name="B 的考试")
    task = client.post(
        f"/api/exams/{exam_b['id']}/plan/tasks", json=_task_payload()
    ).json()

    response = client.put(
        f"/api/plan/tasks/{task['id']}", json={"chapter_id": chapter_a["id"]}
    )
    assert response.status_code == 422


def test_delete_chapter_keeps_tasks_of_other_users(client):
    """修复前遗留的脏数据不得被其他用户删除章节时连带清除。"""
    register(client, "a@example.com")
    exam_a = create_exam(client)
    subject_a = create_subject(client, exam_a["id"])
    chapter_a = create_chapter(client, subject_a["id"])
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    exam_b = create_exam(client, name="B 的考试")
    client.post("/api/auth/logout")

    # 绕过 API 直接落库，模拟修复前已经写入的跨租户引用。
    with SessionLocal() as db:
        rogue = PlanTask(
            exam_id=exam_b["id"],
            chapter_id=chapter_a["id"],
            scheduled_date=today_local(),
            title="历史脏数据",
            est_minutes=30,
        )
        db.add(rogue)
        db.commit()
        rogue_id = rogue.id

    assert login(client, email="a@example.com").status_code == 200
    # A 自己的章节没有 A 的任务引用，B 的脏数据既不该触发 409，也不该被删。
    assert client.delete(f"/api/chapters/{chapter_a['id']}").status_code == 204

    assert login(client, email="b@example.com").status_code == 200
    plan_b = client.get(f"/api/exams/{exam_b['id']}/plan").json()
    assert rogue_id in {task["id"] for task in plan_b["tasks"]}


def test_delete_chapter_still_removes_own_tasks(client):
    """收窄过滤后，本人的任务仍必须被一并删除（spec 要求）。"""
    register(client)
    exam = create_exam(client)
    subject = create_subject(client, exam["id"])
    chapter = create_chapter(client, subject["id"])
    task = client.post(
        f"/api/exams/{exam['id']}/plan/tasks",
        json=_task_payload(subject_id=subject["id"], chapter_id=chapter["id"]),
    ).json()

    conflict = client.delete(f"/api/chapters/{chapter['id']}")
    assert conflict.status_code == 409

    assert client.delete(f"/api/chapters/{chapter['id']}?confirm=true").status_code == 204
    plan = client.get(f"/api/exams/{exam['id']}/plan").json()
    assert task["id"] not in {t["id"] for t in plan["tasks"]}


def test_history_of_another_users_conversation_is_404(client):
    register(client, "a@example.com")
    conversation = client.post("/api/chat/conversations").json()
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    response = client.get(
        "/api/chat/messages", params={"conversation_id": conversation["id"]}
    )
    assert response.status_code == 404


def test_delete_of_another_users_conversation_is_404(client):
    register(client, "a@example.com")
    conversation = client.post("/api/chat/conversations").json()
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    assert (
        client.delete(f"/api/chat/conversations/{conversation['id']}").status_code == 404
    )

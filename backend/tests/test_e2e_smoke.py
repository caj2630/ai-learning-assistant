from tests.utils import create_exam, login, register


def test_full_user_flow(client, fake_llm):
    # 1. register
    assert register(client).status_code == 201

    # 2. generate and apply a study plan
    exam = create_exam(client)
    generated = client.post(f"/api/exams/{exam['id']}/plan/generate")
    assert generated.status_code == 200
    draft = generated.json()["draft"]
    applied = client.post(f"/api/exams/{exam['id']}/plan/apply?replace=true", json=draft)
    assert applied.status_code == 200
    tasks = applied.json()["tasks"]
    assert tasks

    # 3. today's recommendation
    recommendation = client.get("/api/recommendations/today")
    assert recommendation.status_code == 200
    assert len(recommendation.json()["items"]) >= 1

    # 4. check in on the first task
    task_id = tasks[0]["id"]
    checked = client.post(
        "/api/logs",
        json={"task_id": task_id, "completed": True, "duration_minutes": 30, "mastery": 4},
    )
    assert checked.status_code == 200

    # 5. dashboard reflects the work
    dashboard = client.get("/api/dashboard/summary").json()
    assert dashboard["total_minutes"] >= 30
    assert dashboard["today"]["completed"] >= 1

    # 6. logout then log in again
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/dashboard/summary").status_code == 401
    assert login(client).status_code == 200
    assert client.get("/api/dashboard/summary").status_code == 200

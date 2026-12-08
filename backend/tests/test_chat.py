from tests.utils import create_exam, create_subject, create_task, register


def test_chat_requires_auth(client):
    assert client.get("/api/chat/messages").status_code == 401
    assert client.post("/api/chat/messages", json={"content": "你好"}).status_code == 401


def test_send_message_persists_both_sides(client, fake_llm):
    register(client)
    response = client.post("/api/chat/messages", json={"content": "这周先学什么？"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "这周先学什么？"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["assistant_message"]["generated_by"] == "llm"

    history = client.get("/api/chat/messages").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "这周先学什么？"


def test_send_message_rejects_blank(client, fake_llm):
    register(client)
    assert client.post("/api/chat/messages", json={"content": "   "}).status_code == 422
    assert client.post("/api/chat/messages", json={"content": ""}).status_code == 422


def test_history_is_replayed_to_model(client, fake_llm):
    register(client)
    client.post("/api/chat/messages", json={"content": "第一问"})
    client.post("/api/chat/messages", json={"content": "第二问"})

    last_call = fake_llm["client"].chat_calls[-1]
    roles = [item["role"] for item in last_call["history"]]
    assert roles == ["user", "assistant", "user"]
    assert last_call["history"][0]["content"] == "第一问"


def test_context_carries_study_data(client, fake_llm):
    register(client)
    exam = create_exam(client, name="四级", days_ahead=20)
    subject = create_subject(client, exam["id"], name="听力")
    create_task(client, exam["id"], subject_id=subject["id"], title="精听第一篇")

    context = client.get("/api/chat/context").json()
    assert context["exams"][0]["name"] == "四级"
    assert context["exams"][0]["days_left"] == 20
    assert context["today_tasks"][0]["title"] == "精听第一篇"
    assert context["subjects"][0]["name"] == "听力"


def test_llm_failure_falls_back_to_rules(client, fake_llm):
    register(client)
    exam = create_exam(client, name="四级", days_ahead=20)
    create_task(client, exam["id"], title="背单词")
    fake_llm["client"].fail = True

    body = client.post("/api/chat/messages", json={"content": "今天学什么？"}).json()
    assert body["assistant_message"]["generated_by"] == "rules"
    assert "AI 服务暂时不可用" in body["assistant_message"]["content"]
    assert "背单词" in body["assistant_message"]["content"]


def test_clear_messages(client, fake_llm):
    register(client)
    client.post("/api/chat/messages", json={"content": "你好"})
    assert client.get("/api/chat/messages").json()

    assert client.delete("/api/chat/messages").status_code == 204
    assert client.get("/api/chat/messages").json() == []


def test_messages_are_isolated_between_users(client, fake_llm):
    register(client, email="a@example.com")
    client.post("/api/chat/messages", json={"content": "A 的问题"})
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/messages").json() == []

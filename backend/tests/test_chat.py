import json

from sqlalchemy import select

from app.db import SessionLocal
from app.models import ChatMessage, User
from app.routers.chat import _reply_events
from app.services.chat import build_context
from app.services.stats import local_today
from tests.utils import create_exam, create_subject, create_task, register


def parse_events(text: str) -> list[tuple[str, dict]]:
    """Parse an SSE body into (event, payload) pairs."""
    events: list[tuple[str, dict]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data = line[len("data:") :].strip()
        events.append((name, json.loads(data) if data else {}))
    return events


def read_events(response) -> list[tuple[str, dict]]:
    return parse_events(response.text)


def drain_and_close(fake_llm, after_event: str) -> list[tuple[str, dict]]:
    """Consume the reply stream and close it early, like a hanging-up client.

    ``TestClient`` always drains the full body, so it cannot express a client
    that goes away mid-stream. Closing the generator is what actually happens
    when the browser aborts: ``GeneratorExit`` fires inside the ``finally``.
    """
    with SessionLocal() as db:
        user = db.scalar(select(User).order_by(User.id.desc()))
        context = build_context(db, user, local_today(user.timezone))
        user_id = user.id
        # The route saves the user message before the stream opens.
        db.add(ChatMessage(user_id=user_id, role="user", content="你好"))
        db.commit()

    events: list[tuple[str, dict]] = []
    stream = _reply_events(user_id, {"id": 0}, [], context, fake_llm["client"])
    try:
        for raw in stream:
            events.extend(parse_events(raw))
            if events[-1][0] == after_event:
                break
    finally:
        stream.close()
    return events


def test_chat_requires_auth(client):
    assert client.get("/api/chat/messages").status_code == 401
    assert client.post("/api/chat/messages", json={"content": "你好"}).status_code == 401
    assert client.post("/api/chat/messages/stream", json={"content": "你好"}).status_code == 401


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


# --------------------------------------------------------------------------- streaming


def test_stream_emits_meta_deltas_and_done(client, fake_llm):
    register(client)
    response = client.post("/api/chat/messages/stream", json={"content": "这周先学什么？"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"

    events = read_events(response)
    assert [name for name, _ in events] == ["meta", "delta", "delta", "done"]
    assert events[0][1]["user_message"]["content"] == "这周先学什么？"
    assert events[1][1]["text"] + events[2][1]["text"] == "已收到 1 条上下文"

    done = events[-1][1]["assistant_message"]
    assert done["role"] == "assistant"
    assert done["content"] == "已收到 1 条上下文"
    assert done["generated_by"] == "llm"

    history = client.get("/api/chat/messages").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 1 条上下文"


def test_stream_rejects_blank_without_saving(client, fake_llm):
    register(client)
    assert client.post("/api/chat/messages/stream", json={"content": "   "}).status_code == 422
    assert client.get("/api/chat/messages").json() == []


def test_stream_falls_back_to_rules_before_any_delta(client, fake_llm):
    register(client)
    exam = create_exam(client, name="四级", days_ahead=20)
    create_task(client, exam["id"], title="背单词")
    fake_llm["client"].fail = True

    events = read_events(client.post("/api/chat/messages/stream", json={"content": "今天学什么？"}))
    assert [name for name, _ in events] == ["meta", "delta", "done"]
    reply = events[-1][1]["assistant_message"]
    assert reply["generated_by"] == "rules"
    assert "AI 服务暂时不可用" in reply["content"]
    assert "背单词" in reply["content"]


def test_stream_midway_failure_keeps_partial_reply(client, fake_llm):
    register(client)
    fake_llm["client"].fail_after = True

    events = read_events(client.post("/api/chat/messages/stream", json={"content": "你好"}))
    assert [name for name, _ in events] == ["meta", "delta", "error"]
    assert "生成中断" in events[-1][1]["detail"]

    history = client.get("/api/chat/messages").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 "
    assert history[1]["generated_by"] == "llm"


def test_stream_keeps_partial_reply_when_client_disconnects(client, fake_llm):
    register(client)
    events = drain_and_close(fake_llm, after_event="delta")

    assert [name for name, _ in events] == ["meta", "delta"]

    history = client.get("/api/chat/messages").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 "
    assert history[1]["generated_by"] == "llm"


def test_stream_saves_nothing_extra_when_no_content_yet(client, fake_llm):
    register(client)
    events = drain_and_close(fake_llm, after_event="meta")

    assert [name for name, _ in events] == ["meta"]

    history = client.get("/api/chat/messages").json()
    assert [m["role"] for m in history] == ["user"]


def test_stream_replays_history_to_model(client, fake_llm):
    register(client)
    client.post("/api/chat/messages", json={"content": "第一问"})
    client.post("/api/chat/messages/stream", json={"content": "第二问"})

    last_call = fake_llm["client"].chat_calls[-1]
    assert [item["role"] for item in last_call["history"]] == ["user", "assistant", "user"]
    assert last_call["history"][0]["content"] == "第一问"


def test_stream_messages_are_isolated_between_users(client, fake_llm):
    register(client, email="a@example.com")
    client.post("/api/chat/messages/stream", json={"content": "A 的问题"})
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/messages").json() == []

"""AI chat: conversations, per-conversation history, sending, streaming, retrieval."""

import json
from datetime import datetime

import pytest
from sqlalchemy import event, func, select

from app.db import SessionLocal, engine
from app.models import ChatConversation, ChatMessage, User
from app.routers import chat as chat_router
from app.routers.chat import _reply_events
from app.schemas import ChatMessageOut
from app.services.chat import build_context
from app.services.stats import local_today
from tests.utils import (
    chat_history,
    create_conversation,
    create_exam,
    create_subject,
    create_task,
    insert_conversation,
    login,
    register,
    send_message,
    stream_message,
)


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


def drain_and_close(fake_llm, after_event: str, **kwargs) -> tuple[list, int]:
    """Consume the reply stream and close it early, like a hanging-up client.

    ``TestClient`` always drains the full body, so it cannot express a client
    that goes away mid-stream. Closing the generator is what actually happens
    when the browser aborts: ``GeneratorExit`` fires inside the ``finally``.

    Returns the events seen so far and the conversation they belong to.
    """
    with SessionLocal() as db:
        user = db.scalar(select(User).order_by(User.id.desc()))
        context = build_context(db, user, local_today(user.timezone))
        user_id = user.id
        conversation = ChatConversation(user_id=user_id, title="测试会话")
        db.add(conversation)
        db.flush()
        conversation_id = conversation.id
        # The route saves the user message before the stream opens.
        db.add(
            ChatMessage(
                user_id=user_id,
                conversation_id=conversation_id,
                role="user",
                content="你好",
            )
        )
        db.commit()

    events: list[tuple[str, dict]] = []
    stream = _reply_events(
        user_id, conversation_id, {"id": 0}, [], context, fake_llm["client"], **kwargs
    )
    try:
        for raw in stream:
            events.extend(parse_events(raw))
            if events[-1][0] == after_event:
                break
    finally:
        stream.close()
    return events, conversation_id


# --------------------------------------------------------------------------- auth


def test_chat_requires_auth(client):
    assert client.get("/api/chat/conversations").status_code == 401
    assert client.post("/api/chat/conversations").status_code == 401
    assert client.get("/api/chat/messages").status_code == 401
    assert client.post("/api/chat/messages", json={"content": "你好"}).status_code == 401
    assert (
        client.post("/api/chat/messages/stream", json={"content": "你好"}).status_code
        == 401
    )
    assert client.delete("/api/chat/conversations/1").status_code == 401


# --------------------------------------------------------------------------- conversations


def test_new_conversation_is_empty_and_unnamed(client):
    register(client)
    conversation = create_conversation(client)

    assert conversation["title"] == "新对话"
    assert conversation["message_count"] == 0
    assert chat_history(client, conversation["id"]) == []


def test_conversation_list_is_empty_without_conversations(client):
    register(client)
    assert client.get("/api/chat/conversations").json() == []


def test_conversation_list_carries_message_count(client, fake_llm):
    register(client)
    first = create_conversation(client)
    second = insert_conversation(client)
    send_message(client, first["id"], "第一问")

    listed = client.get("/api/chat/conversations").json()
    by_id = {item["id"]: item for item in listed}
    assert by_id[first["id"]]["message_count"] == 2
    assert by_id[second["id"]]["message_count"] == 0


def test_conversation_list_honours_limit(client):
    register(client)
    for _ in range(3):
        insert_conversation(client)

    assert len(client.get("/api/chat/conversations").json()) == 3
    assert len(client.get("/api/chat/conversations?limit=2").json()) == 2


def test_conversation_list_is_isolated_between_users(client):
    register(client, email="a@example.com")
    create_conversation(client)
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/conversations").json() == []


def test_delete_conversation_removes_its_messages(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "你好")
    assert chat_history(client, conversation["id"])

    assert client.delete(f"/api/chat/conversations/{conversation['id']}").status_code == 204

    assert client.get("/api/chat/conversations").json() == []
    assert (
        client.get(
            "/api/chat/messages", params={"conversation_id": conversation["id"]}
        ).status_code
        == 404
    )


def test_delete_unknown_conversation_is_404(client):
    register(client)
    assert client.delete("/api/chat/conversations/999").status_code == 404


def test_cannot_delete_another_users_conversation(client, fake_llm):
    register(client, email="a@example.com")
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "A 的问题")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert (
        client.delete(f"/api/chat/conversations/{conversation['id']}").status_code == 404
    )

    client.post("/api/auth/logout")
    assert login(client, email="a@example.com").status_code == 200
    assert len(chat_history(client, conversation["id"])) == 2


def test_conversation_cap_drops_the_least_recently_active(client, fake_llm, monkeypatch):
    register(client)
    monkeypatch.setattr(chat_router.settings, "chat_conversation_cap", 2)

    first = create_conversation(client)
    second = insert_conversation(client)
    send_message(client, second["id"], "第二个会话")
    send_message(client, first["id"], "让第一个会话重新活跃")

    # Both existing conversations hold messages, so there is no empty one to
    # reuse and this call really creates — which is what pushes past the cap.
    third = create_conversation(client)

    ids = [item["id"] for item in client.get("/api/chat/conversations").json()]
    assert ids == [third["id"], first["id"]]
    assert second["id"] not in ids
    # The dropped conversation takes its messages with it.
    assert (
        client.get(
            "/api/chat/messages", params={"conversation_id": second["id"]}
        ).status_code
        == 404
    )
    assert len(chat_history(client, first["id"])) == 2


def test_create_conversation_is_rate_limited(client):
    register(client)
    statuses = [
        client.post("/api/chat/conversations").status_code for _ in range(20)
    ]
    assert statuses[0] == 201
    assert set(statuses[1:]) == {200}

    assert client.post("/api/chat/conversations").status_code == 429
    # Every call after the first reused the same empty conversation.
    assert len(client.get("/api/chat/conversations?limit=200").json()) == 1


def test_delete_conversation_is_rate_limited(client):
    register(client)
    for _ in range(120):
        assert client.delete("/api/chat/conversations/999").status_code == 404

    assert client.delete("/api/chat/conversations/999").status_code == 429


# ------------------------------------------------------- idempotent conversation creation


def _message_count(client, conversation_id: int) -> int:
    return client.get(
        "/api/chat/messages", params={"conversation_id": conversation_id}
    ).status_code


def _listed_ids(client) -> list[int]:
    return [item["id"] for item in client.get("/api/chat/conversations").json()]


def _insert_message(conversation_id: int, content: str = "并发写入") -> None:
    """Write a message straight into the database, as a concurrent request would."""
    with SessionLocal() as session:
        conversation = session.get(ChatConversation, conversation_id)
        session.add(
            ChatMessage(
                user_id=conversation.user_id,
                conversation_id=conversation_id,
                role="user",
                content=content,
            )
        )
        session.commit()


def test_new_conversation_is_idempotent(client):
    register(client)
    first = client.post("/api/chat/conversations")
    second = client.post("/api/chat/conversations")
    third = client.post("/api/chat/conversations")

    assert first.status_code == 201
    assert second.status_code == 200
    assert third.status_code == 200
    assert first.json()["id"] == second.json()["id"] == third.json()["id"]
    assert _listed_ids(client) == [first.json()["id"]]


def test_reuse_keeps_the_original_timestamps(client):
    register(client)
    created = create_conversation(client)
    reused = create_conversation(client)

    assert reused["id"] == created["id"]
    assert reused["created_at"] == created["created_at"]
    assert reused["updated_at"] == created["updated_at"]


def test_reuse_drops_the_other_empty_conversations(client):
    register(client)
    oldest = insert_conversation(client)
    middle = insert_conversation(client)
    newest = insert_conversation(client)

    reused = create_conversation(client)

    # The most recently active empty conversation wins; the rest are gone.
    assert reused["id"] == newest["id"]
    assert _listed_ids(client) == [newest["id"]]
    assert _message_count(client, oldest["id"]) == 404
    assert _message_count(client, middle["id"]) == 404
    assert _message_count(client, newest["id"]) == 200


def test_conversations_with_messages_are_never_cleaned_up(client, fake_llm):
    register(client)
    with_messages = create_conversation(client)
    send_message(client, with_messages["id"], "第一个有内容的问题")
    other = insert_conversation(client)
    send_message(client, other["id"], "第二个有内容的问题")
    empty = insert_conversation(client)

    before = {item["id"]: item for item in client.get("/api/chat/conversations").json()}
    reused = create_conversation(client)
    after = {item["id"]: item for item in client.get("/api/chat/conversations").json()}

    assert reused["id"] == empty["id"]
    for conversation_id in (with_messages["id"], other["id"]):
        assert after[conversation_id] == before[conversation_id]
    assert [m["content"] for m in chat_history(client, with_messages["id"])][0] == (
        "第一个有内容的问题"
    )
    assert [m["content"] for m in chat_history(client, other["id"])][0] == (
        "第二个有内容的问题"
    )
    assert _listed_ids(client) == sorted(
        [with_messages["id"], other["id"], empty["id"]], reverse=True
    )


def test_conversation_stops_being_empty_once_it_has_a_message(client, fake_llm):
    register(client)
    filled = create_conversation(client)
    send_message(client, filled["id"], "已经聊过了")

    fresh = create_conversation(client)

    assert fresh["id"] != filled["id"]
    assert _message_count(client, filled["id"]) == 200
    assert len(chat_history(client, filled["id"])) == 2
    assert chat_history(client, fresh["id"]) == []


def test_emptiness_ignores_the_title(client):
    """A conversation holding messages is not empty, whatever its title says."""
    register(client)
    default_titled = insert_conversation(client)
    _insert_message(default_titled["id"], "标题仍是默认值的一条消息")

    reused = create_conversation(client)

    assert reused["id"] != default_titled["id"]
    assert _message_count(client, default_titled["id"]) == 200
    assert [m["content"] for m in chat_history(client, default_titled["id"])] == [
        "标题仍是默认值的一条消息"
    ]


def test_cleanup_keeps_a_conversation_that_gained_a_message(client):
    """Cleanup must re-check emptiness inside the delete, not reuse an earlier read.

    A message committed right before the delete statement runs has to survive.
    An implementation that looks the empty conversations up first and deletes
    those ids afterwards loses it.
    """
    register(client)
    survivor = insert_conversation(client)
    doomed = insert_conversation(client)
    injected = {"done": False}

    def commit_before_delete(conn, cursor, statement, parameters, context, executemany):
        if injected["done"] or not statement.lstrip().upper().startswith("DELETE"):
            return
        injected["done"] = True
        _insert_message(survivor["id"], "删除语句执行之前提交的消息")

    event.listen(engine, "before_cursor_execute", commit_before_delete)
    try:
        reused = create_conversation(client)
    finally:
        event.remove(engine, "before_cursor_execute", commit_before_delete)

    assert injected["done"], "删除语句没有执行，注入点失效"
    assert reused["id"] == doomed["id"]
    assert _message_count(client, survivor["id"]) == 200
    assert [m["content"] for m in chat_history(client, survivor["id"])] == [
        "删除语句执行之前提交的消息"
    ]


def test_reuse_never_trims_conversations(client, fake_llm, monkeypatch):
    register(client)
    monkeypatch.setattr(chat_router.settings, "chat_conversation_cap", 2)

    kept = create_conversation(client)
    send_message(client, kept["id"], "有内容的会话不能被裁掉")
    empty = insert_conversation(client)

    reused = create_conversation(client)

    assert reused["id"] == empty["id"]
    assert sorted(_listed_ids(client)) == sorted([kept["id"], empty["id"]])
    assert len(chat_history(client, kept["id"])) == 2


def test_cleanup_is_scoped_to_the_caller(client):
    register(client, email="a@example.com")
    mine = insert_conversation(client)
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    theirs = insert_conversation(client)
    client.post("/api/auth/logout")

    assert login(client, email="a@example.com").status_code == 200
    create_conversation(client)

    client.post("/api/auth/logout")
    assert login(client, email="b@example.com").status_code == 200
    assert _listed_ids(client) == [theirs["id"]]

    client.post("/api/auth/logout")
    assert login(client, email="a@example.com").status_code == 200
    assert mine["id"] in _listed_ids(client)


def test_anonymous_new_conversation_changes_nothing(client):
    register(client)
    existing = insert_conversation(client)
    client.post("/api/auth/logout")

    assert client.post("/api/chat/conversations").status_code == 401

    assert login(client, email="a@example.com").status_code == 200
    assert _listed_ids(client) == [existing["id"]]


def test_message_cap_below_one_is_rejected():
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(chat_message_cap=0)
    with pytest.raises(ValidationError):
        Settings(chat_conversation_cap=0)


# --------------------------------------------------------------------------- titles


def test_first_message_names_the_conversation(client, fake_llm):
    register(client)
    conversation = create_conversation(client)

    send_message(client, conversation["id"], "  这周该优先复习哪一科？\n第二行 ")

    listed = client.get("/api/chat/conversations").json()
    assert listed[0]["title"] == "这周该优先复习哪一科？ 第二行"


def test_later_messages_do_not_rename_the_conversation(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "第一问")
    send_message(client, conversation["id"], "第二问")

    listed = client.get("/api/chat/conversations").json()
    assert listed[0]["title"] == "第一问"


def test_long_first_message_is_truncated_in_the_title(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "问" * 100)

    title = client.get("/api/chat/conversations").json()[0]["title"]
    assert len(title) == 30
    assert "\n" not in title


def test_new_message_moves_a_conversation_to_the_top(client, fake_llm):
    register(client)
    first = create_conversation(client)
    second = insert_conversation(client)
    assert [c["id"] for c in client.get("/api/chat/conversations").json()] == [
        second["id"],
        first["id"],
    ]

    send_message(client, first["id"], "让第一个会话排上来")

    assert [c["id"] for c in client.get("/api/chat/conversations").json()] == [
        first["id"],
        second["id"],
    ]


# --------------------------------------------------------------------------- sending


def test_send_message_persists_both_sides(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    response = send_message(client, conversation["id"], "这周先学什么？")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "这周先学什么？"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["assistant_message"]["generated_by"] == "llm"

    history = chat_history(client, conversation["id"])
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "这周先学什么？"


def test_send_message_rejects_blank(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    assert send_message(client, conversation["id"], "   ").status_code == 422
    assert send_message(client, conversation["id"], "").status_code == 422
    assert chat_history(client, conversation["id"]) == []


def test_send_without_conversation_is_rejected(client, fake_llm):
    register(client)
    response = client.post("/api/chat/messages", json={"content": "你好"})
    assert response.status_code == 422
    assert client.get("/api/chat/messages").status_code == 422


def test_send_to_unknown_conversation_is_404(client, fake_llm):
    register(client)
    assert send_message(client, 999, "你好").status_code == 404
    assert client.get("/api/chat/conversations").json() == []


def test_send_to_another_users_conversation_is_404(client, fake_llm):
    register(client, email="a@example.com")
    conversation = create_conversation(client)
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert send_message(client, conversation["id"], "偷看").status_code == 404
    assert stream_message(client, conversation["id"], "偷看").status_code == 404

    client.post("/api/auth/logout")
    assert login(client, email="a@example.com").status_code == 200
    assert chat_history(client, conversation["id"]) == []


def test_history_is_scoped_to_one_conversation(client, fake_llm):
    register(client)
    first = create_conversation(client)
    second = insert_conversation(client)
    send_message(client, first["id"], "第一个会话的问题")
    send_message(client, second["id"], "第二个会话的问题")

    assert [m["content"] for m in chat_history(client, first["id"])][0] == "第一个会话的问题"
    assert [m["content"] for m in chat_history(client, second["id"])][0] == "第二个会话的问题"
    assert len(chat_history(client, first["id"])) == 2


def test_history_is_replayed_to_model(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "第一问")
    send_message(client, conversation["id"], "第二问")

    last_call = fake_llm["client"].chat_calls[-1]
    roles = [item["role"] for item in last_call["history"]]
    assert roles == ["user", "assistant", "user"]
    assert last_call["history"][0]["content"] == "第一问"


def test_other_conversations_stay_out_of_the_context(client, fake_llm):
    register(client)
    first = create_conversation(client)
    send_message(client, first["id"], "旧话题")

    second = create_conversation(client)
    send_message(client, second["id"], "新话题")

    last_call = fake_llm["client"].chat_calls[-1]
    assert [item["content"] for item in last_call["history"]] == ["新话题"]


def test_message_cap_trims_only_the_current_conversation(
    client, fake_llm, monkeypatch
):
    register(client)
    monkeypatch.setattr(chat_router.settings, "chat_message_cap", 2)
    first = create_conversation(client)
    second = insert_conversation(client)

    send_message(client, first["id"], "一")
    send_message(client, second["id"], "别的会话")
    send_message(client, first["id"], "二")

    history = chat_history(client, first["id"])
    assert [m["content"] for m in history] == ["二", "已收到 3 条上下文"]
    assert len(chat_history(client, second["id"])) == 2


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
    conversation = create_conversation(client)
    fake_llm["client"].fail = True

    body = send_message(client, conversation["id"], "今天学什么？").json()
    assert body["assistant_message"]["generated_by"] == "rules"
    assert "AI 服务暂时不可用" in body["assistant_message"]["content"]
    assert "背单词" in body["assistant_message"]["content"]


def test_messages_are_isolated_between_users(client, fake_llm):
    register(client, email="a@example.com")
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "A 的问题")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/conversations").json() == []
    assert (
        client.get(
            "/api/chat/messages", params={"conversation_id": conversation["id"]}
        ).status_code
        == 404
    )


def test_legacy_clear_endpoint_is_gone(client):
    register(client)
    assert client.delete("/api/chat/messages").status_code in (404, 405)


# --------------------------------------------------------------------------- streaming


def test_stream_emits_meta_deltas_and_done(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    response = stream_message(client, conversation["id"], "这周先学什么？")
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

    history = chat_history(client, conversation["id"])
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 1 条上下文"


def test_stream_rejects_blank_without_saving(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    assert stream_message(client, conversation["id"], "   ").status_code == 422
    assert chat_history(client, conversation["id"]) == []


def test_stream_without_conversation_is_rejected(client, fake_llm):
    register(client)
    response = client.post("/api/chat/messages/stream", json={"content": "你好"})
    assert response.status_code == 422
    assert client.get("/api/chat/conversations").json() == []


def test_stream_falls_back_to_rules_before_any_delta(client, fake_llm):
    register(client)
    exam = create_exam(client, name="四级", days_ahead=20)
    create_task(client, exam["id"], title="背单词")
    conversation = create_conversation(client)
    fake_llm["client"].fail = True

    events = read_events(stream_message(client, conversation["id"], "今天学什么？"))
    assert [name for name, _ in events] == ["meta", "delta", "done"]
    reply = events[-1][1]["assistant_message"]
    assert reply["generated_by"] == "rules"
    assert "AI 服务暂时不可用" in reply["content"]
    assert "背单词" in reply["content"]


def test_stream_midway_failure_keeps_partial_reply(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    fake_llm["client"].fail_after = True

    events = read_events(stream_message(client, conversation["id"], "你好"))
    assert [name for name, _ in events] == ["meta", "delta", "error"]
    assert "生成中断" in events[-1][1]["detail"]

    history = chat_history(client, conversation["id"])
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 "
    assert history[1]["generated_by"] == "llm"


def test_stream_keeps_partial_reply_when_client_disconnects(client, fake_llm):
    register(client)
    events, conversation_id = drain_and_close(fake_llm, after_event="delta")

    assert [name for name, _ in events] == ["meta", "delta"]

    history = chat_history(client, conversation_id)
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["content"] == "已收到 "
    assert history[1]["generated_by"] == "llm"


def test_stream_saves_nothing_extra_when_no_content_yet(client, fake_llm):
    register(client)
    events, conversation_id = drain_and_close(fake_llm, after_event="meta")

    assert [name for name, _ in events] == ["meta"]

    history = chat_history(client, conversation_id)
    assert [m["role"] for m in history] == ["user"]


def test_stream_replays_history_to_model(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "第一问")
    stream_message(client, conversation["id"], "第二问")

    last_call = fake_llm["client"].chat_calls[-1]
    assert [item["role"] for item in last_call["history"]] == ["user", "assistant", "user"]
    assert last_call["history"][0]["content"] == "第一问"


def test_stream_messages_are_isolated_between_users(client, fake_llm):
    register(client, email="a@example.com")
    conversation = create_conversation(client)
    stream_message(client, conversation["id"], "A 的问题")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/conversations").json() == []


# --------------------------------------------------------------------------- knowledge retrieval


def _paste(client, title: str, content: str):
    response = client.post(
        "/api/knowledge/documents/text", json={"title": title, "content": content}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_reply_is_grounded_on_knowledge_hits(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法包括直接法和间接法。")
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "现金流量表怎么编制？").json()
    citations = body["assistant_message"]["citations"]
    assert citations and citations[0]["title"] == "会计讲义"
    assert citations[0]["chunk_index"] == 0
    assert "现金流量表" in fake_llm["client"].chat_calls[-1]["references"]


def test_reply_without_hits_cites_nothing(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "量子力学怎么学？").json()
    assert body["assistant_message"]["citations"] == []
    assert fake_llm["client"].chat_calls[-1]["references"] == ""


def test_reply_without_documents_skips_retrieval(client, fake_llm):
    register(client)
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "今天学什么？").json()
    assert body["assistant_message"]["citations"] == []
    assert fake_llm["client"].chat_calls[-1]["references"] == ""


def test_use_knowledge_false_skips_retrieval(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)

    body = send_message(
        client, conversation["id"], "现金流量表怎么编制？", use_knowledge=False
    ).json()
    assert body["assistant_message"]["citations"] == []
    assert fake_llm["client"].chat_calls[-1]["references"] == ""


def test_retrieval_failure_does_not_break_the_reply(client, fake_llm, monkeypatch):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)

    def boom(*args, **kwargs):
        raise RuntimeError("索引坏了")

    monkeypatch.setattr(chat_router, "search", boom)
    response = send_message(client, conversation["id"], "现金流量表怎么编制？")
    assert response.status_code == 201, response.text
    assert response.json()["assistant_message"]["citations"] == []


def test_rule_fallback_reply_cites_nothing(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)
    fake_llm["client"].fail = True

    body = send_message(client, conversation["id"], "现金流量表怎么编制？").json()
    assert body["assistant_message"]["generated_by"] == "rules"
    assert body["assistant_message"]["citations"] == []


def test_citations_are_returned_in_history(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "现金流量表怎么编制？")

    history = chat_history(client, conversation["id"])
    assert history[1]["citations"][0]["title"] == "会计讲义"


def test_history_tolerates_legacy_null_citations():
    """Pre-upgrade rows hold NULL; serialising one must not raise.

    ``create_all`` makes the column NOT NULL, so the legacy shape can only be
    built through the response model directly.
    """
    legacy = ChatMessage(
        id=1,
        user_id=1,
        conversation_id=1,
        role="user",
        content="旧消息",
        generated_by="llm",
        citations=None,
        created_at=datetime.now(),
    )

    out = ChatMessageOut.model_validate(legacy)
    assert out.citations == []


def test_stream_reply_carries_citations(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)

    events = read_events(
        stream_message(client, conversation["id"], "现金流量表怎么编制？")
    )
    saved = events[-1][1]["assistant_message"]
    assert saved["citations"][0]["title"] == "会计讲义"


def test_stream_rule_fallback_cites_nothing(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法。")
    conversation = create_conversation(client)
    fake_llm["client"].fail = True

    events = read_events(
        stream_message(client, conversation["id"], "现金流量表怎么编制？")
    )
    saved = events[-1][1]["assistant_message"]
    assert saved["generated_by"] == "rules"
    assert saved["citations"] == []


def test_stream_partial_reply_keeps_citations(client, fake_llm):
    register(client)
    citations = [
        {"document_id": 1, "title": "会计讲义", "chunk_index": 0, "score": 0.5}
    ]
    _events, conversation_id = drain_and_close(
        fake_llm, after_event="delta", citations=citations
    )

    history = chat_history(client, conversation_id)
    assert history[1]["content"] == "已收到 "
    assert history[1]["citations"][0]["title"] == "会计讲义"


def test_citations_do_not_leak_between_users(client, fake_llm):
    register(client, email="a@example.com")
    _paste(client, "A 的讲义", "A 的现金流量表笔记")
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "现金流量表怎么编制？")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/chat/conversations").json() == []


# --------------------------------------------------------------------------- parent-child injection


def _paste_mode(client, title: str, content: str, **extra):
    response = client.post(
        "/api/knowledge/documents/text",
        json={"title": title, "content": content, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _four_sections() -> str:
    return "\n\n".join(
        f"## 第 {index} 章\n\n第 {index} 章讲解现金流量表的编制方法。" for index in range(1, 5)
    )


def test_parent_section_is_injected_once_per_section(client, fake_llm):
    register(client)
    body = "## 一章\n\n" + ("现金流量表" * 60) + "\n\n" + ("现金流量表的编制" * 40)
    _paste_mode(client, "讲义", body, chunk_mode="parent-child", chunk_preset="fine")
    conversation = create_conversation(client)

    send_message(client, conversation["id"], "现金流量表怎么编制？")

    references = fake_llm["client"].chat_calls[-1]["references"]
    assert references.count("【讲义 › 一章】") == 1


def test_only_three_parent_sections_are_injected(client, fake_llm):
    register(client)
    _paste_mode(client, "讲义", _four_sections(), chunk_mode="parent-child")
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "现金流量表怎么编制？").json()

    citations = body["assistant_message"]["citations"]
    assert len(citations) == 3
    assert len({item["section_index"] for item in citations}) == 3


def test_parent_citations_carry_the_section(client, fake_llm):
    register(client)
    _paste_mode(client, "讲义", _four_sections(), chunk_mode="parent-child")
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "现金流量表怎么编制？").json()

    citation = body["assistant_message"]["citations"][0]
    assert citation["title"] == "讲义"
    assert citation["section_index"] is not None
    assert citation["section_heading"].startswith("第 ")
    assert citation["chunk_index"] is None


def test_long_parent_section_is_truncated_and_marked(client, fake_llm):
    register(client)
    body = "## 长章\n\n" + ("现金流量表的编制方法" * 200)
    _paste_mode(client, "讲义", body, chunk_mode="parent-child", chunk_preset="coarse")
    conversation = create_conversation(client)

    send_message(client, conversation["id"], "现金流量表怎么编制？")

    references = fake_llm["client"].chat_calls[-1]["references"]
    assert "内容已截断" in references


def test_auto_mode_still_injects_individual_chunks(client, fake_llm):
    register(client)
    _paste(client, "会计讲义", "现金流量表的编制方法包括直接法和间接法。")
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "现金流量表怎么编制？").json()

    citation = body["assistant_message"]["citations"][0]
    assert citation["chunk_index"] == 0
    assert citation["section_index"] is None
    assert "片段 #0" in fake_llm["client"].chat_calls[-1]["references"]


def test_parent_injection_respects_the_total_budget(client, fake_llm):
    register(client)
    body = "\n\n".join(
        f"## 第 {index} 章\n\n" + ("现金流量表的编制方法" * 90) for index in range(1, 5)
    )
    _paste_mode(client, "讲义", body, chunk_mode="parent-child", chunk_preset="coarse")
    conversation = create_conversation(client)

    send_message(client, conversation["id"], "现金流量表怎么编制？")

    references = fake_llm["client"].chat_calls[-1]["references"]
    assert len(references) <= 3000 + 200


def test_stream_and_blocking_paths_cite_the_same_way(client, fake_llm):
    register(client)
    _paste_mode(client, "讲义", _four_sections(), chunk_mode="parent-child")
    conversation = create_conversation(client)

    blocking = send_message(client, conversation["id"], "现金流量表怎么编制？").json()
    events = read_events(
        stream_message(client, conversation["id"], "现金流量表怎么编制？")
    )

    streamed = events[-1][1]["assistant_message"]["citations"]
    assert streamed == blocking["assistant_message"]["citations"]


# --------------------------------------------------------------------------- account deletion


def test_account_deletion_removes_conversations_and_messages(client, fake_llm):
    """Deleting the account must not leave chat rows behind.

    ``delete_account`` relies on ``ON DELETE CASCADE``; an upgraded database
    has no foreign key on ``conversation_id``, so this guards the path where
    messages can only be reached through ``user_id``.
    """
    register(client)
    conversation = create_conversation(client)
    send_message(client, conversation["id"], "你好")

    response = client.request(
        "DELETE", "/api/auth/me", json={"password": "Password123"}
    )
    assert response.status_code == 200, response.text

    with SessionLocal() as db:
        conversations = db.scalar(select(func.count()).select_from(ChatConversation))
        messages = db.scalar(select(func.count()).select_from(ChatMessage))
    assert conversations == 0
    assert messages == 0


# --------------------------------------------------------------------------- token usage


def test_reply_records_token_usage(client, fake_llm):
    register(client)
    conversation = create_conversation(client)

    body = send_message(client, conversation["id"], "这周先学什么？").json()
    assistant = body["assistant_message"]
    assert assistant["prompt_tokens"] == 120
    assert assistant["completion_tokens"] == 45
    assert assistant["total_tokens"] == 165
    # The question itself was not billed by the provider.
    assert body["user_message"]["total_tokens"] is None

    # Usage survives a reload: it is stored, not just echoed back.
    history = chat_history(client, conversation["id"])
    assert history[1]["total_tokens"] == 165


def test_stream_done_event_carries_token_usage(client, fake_llm):
    register(client)
    conversation = create_conversation(client)

    events = read_events(stream_message(client, conversation["id"], "你好"))
    done = events[-1][1]["assistant_message"]
    assert done["total_tokens"] == 165
    assert chat_history(client, conversation["id"])[1]["prompt_tokens"] == 120


def test_usage_is_null_when_the_provider_reports_none(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    fake_llm["client"].usage = None

    assistant = send_message(client, conversation["id"], "你好").json()["assistant_message"]
    assert assistant["prompt_tokens"] is None
    assert assistant["completion_tokens"] is None
    assert assistant["total_tokens"] is None


def test_rule_based_reply_has_no_usage(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    fake_llm["client"].fail = True

    assistant = send_message(client, conversation["id"], "你好").json()["assistant_message"]
    assert assistant["generated_by"] == "rules"
    assert assistant["total_tokens"] is None


def test_interrupted_stream_saves_no_usage(client, fake_llm):
    register(client)
    conversation = create_conversation(client)
    fake_llm["client"].fail_after = True

    events = read_events(stream_message(client, conversation["id"], "你好"))
    assert events[-1][0] == "error"

    history = chat_history(client, conversation["id"])
    assert history[1]["content"] == "已收到 "
    assert history[1]["total_tokens"] is None

"""Small helpers shared by tests."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.db import SessionLocal
from app.models import CONVERSATION_TITLE_DEFAULT, ChatConversation, utcnow

TZ = ZoneInfo("Asia/Shanghai")


def today_local() -> date:
    return datetime.now(TZ).date()


def register(client, email: str = "a@example.com", password: str = "Password123"):
    return client.post("/api/auth/register", json={"email": email, "password": password})


def login(client, email: str = "a@example.com", password: str = "Password123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def create_conversation(client, title: str | None = None) -> dict:
    """Ask for an empty conversation and return it.

    The endpoint is idempotent: it hands back the existing empty conversation
    instead of piling up a second one, so repeated calls return the same
    conversation until a message lands in it. Tests that need several
    conversations must use ``insert_conversation``.
    """
    response = client.post("/api/chat/conversations")
    assert response.status_code in (200, 201), response.text
    conversation = response.json()
    if title is not None:
        assert conversation["title"] == title
    return conversation


def insert_conversation(client) -> dict:
    """Insert an empty conversation straight into the database.

    Bypasses the idempotent endpoint, which would otherwise return the
    conversation that already exists.
    """
    user_id = client.get("/api/auth/me").json()["id"]
    now = utcnow()
    with SessionLocal() as session:
        conversation = ChatConversation(
            user_id=user_id,
            title=CONVERSATION_TITLE_DEFAULT,
            created_at=now,
            updated_at=now,
        )
        session.add(conversation)
        session.commit()
        session.refresh(conversation)
        return {
            "id": conversation.id,
            "title": conversation.title,
            "message_count": 0,
            "created_at": conversation.created_at.isoformat(),
            "updated_at": conversation.updated_at.isoformat(),
        }


def chat_history(client, conversation_id: int) -> list[dict]:
    return client.get(
        "/api/chat/messages", params={"conversation_id": conversation_id}
    ).json()


def send_message(client, conversation_id: int, content: str, **extra):
    return client.post(
        "/api/chat/messages",
        json={"content": content, "conversation_id": conversation_id, **extra},
    )


def stream_message(client, conversation_id: int, content: str, **extra):
    return client.post(
        "/api/chat/messages/stream",
        json={"content": content, "conversation_id": conversation_id, **extra},
    )


def create_exam(
    client, name: str = "四级", days_ahead: int = 30, daily_minutes: int = 60
) -> dict:
    response = client.post(
        "/api/exams",
        json={
            "name": name,
            "exam_date": (today_local() + timedelta(days=days_ahead)).isoformat(),
            "daily_minutes": daily_minutes,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_subject(client, exam_id: int, name: str = "数学") -> dict:
    response = client.post(f"/api/exams/{exam_id}/subjects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_chapter(client, subject_id: int, name: str = "第一章") -> dict:
    response = client.post(f"/api/subjects/{subject_id}/chapters", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def create_task(
    client,
    exam_id: int,
    *,
    subject_id: int | None = None,
    chapter_id: int | None = None,
    title: str = "任务",
    scheduled_date: date | None = None,
    est_minutes: int = 30,
) -> dict:
    response = client.post(
        f"/api/exams/{exam_id}/plan/tasks",
        json={
            "subject_id": subject_id,
            "chapter_id": chapter_id,
            "scheduled_date": (scheduled_date or today_local()).isoformat(),
            "title": title,
            "est_minutes": est_minutes,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()

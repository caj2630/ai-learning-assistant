from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.db import SessionLocal
from app.jobs.reminders import run_reminders
from app.models import Session, User, UserSettings
from tests.utils import create_exam, create_task, login, register, today_local


def _local(hour: int, minute: int = 0) -> datetime:
    """Today at ``hour:minute`` in the user's timezone (Asia/Shanghai)."""
    return datetime.combine(today_local(), time(hour, minute), tzinfo=ZoneInfo("Asia/Shanghai"))


# --------------------------------------------------------------------------- settings
def test_settings_defaults(client):
    register(client)
    body = client.get("/api/settings").json()
    assert body["email"] == "a@example.com"
    assert body["timezone"] == "Asia/Shanghai"
    assert body["reminder_enabled"] is False
    assert body["reminder_time"] == "20:00"
    assert body["llm_configured"] is False


def test_update_timezone_and_reminder(client):
    register(client)
    response = client.put(
        "/api/settings",
        json={"timezone": "Asia/Tokyo", "reminder_enabled": True, "reminder_time": "7:05"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["timezone"] == "Asia/Tokyo"
    assert body["reminder_enabled"] is True
    assert body["reminder_time"] == "07:05"

    assert client.get("/api/auth/me").json()["timezone"] == "Asia/Tokyo"


def test_rejects_invalid_timezone_and_time(client):
    register(client)
    assert client.put("/api/settings", json={"timezone": "Mars/Olympus"}).status_code == 400
    assert client.put("/api/settings", json={"reminder_time": "25:00"}).status_code == 422
    assert client.put("/api/settings", json={"reminder_time": "2030"}).status_code == 422


def test_settings_are_isolated_between_users(client):
    register(client, email="a@example.com")
    client.put("/api/settings", json={"reminder_enabled": True})
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get("/api/settings").json()["reminder_enabled"] is False


# --------------------------------------------------------------------------- password
def test_change_password(client):
    register(client)
    wrong = client.post(
        "/api/auth/password/change",
        json={"current_password": "WrongPassword1", "new_password": "NewPassword2"},
    )
    assert wrong.status_code == 400

    same = client.post(
        "/api/auth/password/change",
        json={"current_password": "Password123", "new_password": "Password123"},
    )
    assert same.status_code == 400

    ok = client.post(
        "/api/auth/password/change",
        json={"current_password": "Password123", "new_password": "NewPassword2"},
    )
    assert ok.status_code == 200

    # 当前会话仍然有效，旧密码失效
    assert client.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout")
    assert login(client, password="Password123").status_code == 401
    assert login(client, password="NewPassword2").status_code == 200


def test_change_password_revokes_other_sessions(client):
    register(client)
    first_cookie = dict(client.cookies)
    client.post("/api/auth/logout")

    login(client)
    client.post(
        "/api/auth/password/change",
        json={"current_password": "Password123", "new_password": "NewPassword2"},
    )

    client.cookies.clear()
    for key, value in first_cookie.items():
        client.cookies.set(key, value)
    assert client.get("/api/auth/me").status_code == 401


def test_logout_all_revokes_every_session(client):
    register(client)
    first_cookie = dict(client.cookies)
    client.post("/api/auth/logout")
    login(client)

    assert client.post("/api/auth/logout-all").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    client.cookies.clear()
    for key, value in first_cookie.items():
        client.cookies.set(key, value)
    assert client.get("/api/auth/me").status_code == 401


def test_delete_account(client):
    register(client)
    create_exam(client)

    wrong = client.request("DELETE", "/api/auth/me", json={"password": "WrongPassword1"})
    assert wrong.status_code == 400
    assert client.get("/api/auth/me").status_code == 200

    ok = client.request("DELETE", "/api/auth/me", json={"password": "Password123"})
    assert ok.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    with SessionLocal() as db:
        assert db.scalars(select(User)).all() == []
        assert db.scalars(select(Session)).all() == []


# --------------------------------------------------------------------------- reminders
def _enable_reminder(client, reminder_time="20:00"):
    client.put(
        "/api/settings",
        json={"reminder_enabled": True, "reminder_time": reminder_time},
    )


def test_reminder_not_sent_before_time(client, email_recorder):
    register(client)
    exam = create_exam(client)
    create_task(client, exam["id"], title="背单词")
    _enable_reminder(client, "20:00")

    with SessionLocal() as db:
        sent = run_reminders(now=_local(11), db=db, emailer=email_recorder)
    assert sent == 0
    assert email_recorder.sent == []


def test_reminder_sent_once_per_day(client, email_recorder):
    register(client)
    exam = create_exam(client)
    create_task(client, exam["id"], title="背单词")
    _enable_reminder(client, "20:00")

    with SessionLocal() as db:
        assert run_reminders(now=_local(21), db=db, emailer=email_recorder) == 1
        assert run_reminders(now=_local(22), db=db, emailer=email_recorder) == 0

    assert len(email_recorder.sent) == 1
    assert "背单词" in email_recorder.sent[0]["text"]

    with SessionLocal() as db:
        row = db.get(UserSettings, db.scalar(select(User.id)))
        assert row.last_reminder_date == today_local()


def test_reminder_skipped_when_nothing_pending(client, email_recorder):
    register(client)
    exam = create_exam(client)
    create_task(
        client, exam["id"], title="背单词", scheduled_date=today_local() + timedelta(days=3)
    )
    _enable_reminder(client, "20:00")

    with SessionLocal() as db:
        sent = run_reminders(now=_local(21), db=db, emailer=email_recorder)
    assert sent == 0
    assert email_recorder.sent == []

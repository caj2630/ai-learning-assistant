"""Reminder job: email users whose local reminder time has passed today."""

import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..db import SessionLocal
from ..emailer import EmailSender, get_email_sender
from ..models import Exam, PlanTask, User, UserSettings

logger = logging.getLogger("app.reminders")

TASK_LIST_LIMIT = 5


def _pending_tasks(db: OrmSession, user: User, today: date) -> list[PlanTask]:
    """Today's and overdue pending tasks, overdue first."""
    tasks = db.scalars(
        select(PlanTask)
        .join(Exam, Exam.id == PlanTask.exam_id)
        .where(
            Exam.user_id == user.id,
            PlanTask.status == "pending",
            PlanTask.scheduled_date <= today,
        )
        .order_by(PlanTask.scheduled_date, PlanTask.id)
    ).all()
    return list(tasks)


def run_reminders(
    now: datetime | None = None,
    db: OrmSession | None = None,
    emailer: EmailSender | None = None,
) -> int:
    """Send at most one reminder per user per local day. Returns emails sent."""
    owns_session = db is None
    session = db or SessionLocal()
    sender = emailer or get_email_sender()
    current = now or datetime.now(timezone.utc)
    sent = 0
    try:
        users = session.scalars(select(User)).all()
        for user in users:
            row = session.get(UserSettings, user.id)
            if row is None or not row.reminder_enabled:
                continue
            try:
                local_now = current.astimezone(ZoneInfo(user.timezone))
            except Exception:  # noqa: BLE001 - unknown tz falls back to UTC
                local_now = current
            today = local_now.date()
            if row.last_reminder_date == today:
                continue
            if local_now.strftime("%H:%M") < row.reminder_time:
                continue

            tasks = _pending_tasks(session, user, today)
            if not tasks:
                # Nothing to do today: stay quiet instead of sending filler.
                row.last_reminder_date = today
                continue

            lines = "\n".join(f"- {t.title}" for t in tasks[:TASK_LIST_LIMIT])
            more = "" if len(tasks) <= TASK_LIST_LIMIT else f"\n…等共 {len(tasks)} 项"
            sender.send(
                user.email,
                "今天的学习提醒",
                f"你今天还有 {len(tasks)} 个任务待完成：\n{lines}{more}\n\n"
                "打开学习看板开始打卡吧。",
            )
            row.last_reminder_date = today
            sent += 1

        session.commit()
        logger.info("study reminders sent to %s users", sent)
        return sent
    finally:
        if owns_session:
            session.close()

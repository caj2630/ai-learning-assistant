"""Dashboard statistics computed from study logs and plan tasks."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..models import Exam, PlanTask, Recommendation, StudyLog, Subject, User


def local_today(timezone: str) -> date:
    try:
        return datetime.now(ZoneInfo(timezone)).date()
    except Exception:  # noqa: BLE001 - unknown tz falls back to UTC
        return datetime.utcnow().date()


def _checked_in_dates(db: OrmSession, user_id: int) -> set[date]:
    rows = db.scalars(
        select(StudyLog.log_date).where(
            StudyLog.user_id == user_id, StudyLog.completed.is_(True)
        )
    ).all()
    return set(rows)


def compute_streak(dates: set[date], today: date) -> int:
    if not dates:
        return 0
    if today in dates:
        cursor = today
    elif (today - timedelta(days=1)) in dates:
        cursor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _user_tasks(db: OrmSession, user_id: int) -> list[PlanTask]:
    return list(
        db.scalars(
            select(PlanTask).join(Exam, Exam.id == PlanTask.exam_id).where(
                Exam.user_id == user_id
            )
        ).all()
    )


def compute_dashboard(db: OrmSession, user: User, today: date) -> dict:
    tasks = _user_tasks(db, user.id)

    today_tasks = [t for t in tasks if t.scheduled_date == today]
    today_completed = [t for t in today_tasks if t.status == "done"]

    recommendation = db.scalar(
        select(Recommendation).where(
            Recommendation.user_id == user.id, Recommendation.for_date == today
        )
    )
    reco_count = len(recommendation.payload.get("items", [])) if recommendation else 0

    week_start = today - timedelta(days=today.weekday())
    logs = db.scalars(
        select(StudyLog).where(StudyLog.user_id == user.id)
    ).all()
    total_minutes = sum(log.duration_minutes or 0 for log in logs)
    week_minutes = sum(
        log.duration_minutes or 0 for log in logs if log.log_date >= week_start
    )

    done_total = sum(1 for t in tasks if t.status == "done")
    completion_rate = round(done_total / len(tasks), 4) if tasks else 0.0

    subjects = db.scalars(
        select(Subject).join(Exam, Exam.id == Subject.exam_id).where(
            Exam.user_id == user.id
        )
    ).all()
    subject_progress = []
    for subject in subjects:
        subject_tasks = [t for t in tasks if t.subject_id == subject.id]
        done = sum(1 for t in subject_tasks if t.status == "done")
        subject_progress.append(
            {
                "subject_id": subject.id,
                "name": subject.name,
                "total": len(subject_tasks),
                "completed": done,
                "progress": round(done / len(subject_tasks), 4) if subject_tasks else 0.0,
            }
        )

    minutes_by_day: dict[date, int] = {}
    completed_by_day: dict[date, int] = {}
    for log in logs:
        minutes_by_day[log.log_date] = minutes_by_day.get(log.log_date, 0) + (
            log.duration_minutes or 0
        )
        if log.completed:
            completed_by_day[log.log_date] = completed_by_day.get(log.log_date, 0) + 1

    trend = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        trend.append(
            {
                "date": day,
                "minutes": minutes_by_day.get(day, 0),
                "completed": completed_by_day.get(day, 0),
            }
        )

    return {
        "today": {
            "total": len(today_tasks),
            "completed": len(today_completed),
            "pending": len(today_tasks) - len(today_completed),
            "recommendation_count": reco_count,
        },
        "streak_days": compute_streak(_checked_in_dates(db, user.id), today),
        "total_minutes": total_minutes,
        "week_minutes": week_minutes,
        "completion_rate": completion_rate,
        "subjects": subject_progress,
        "trend": trend,
    }

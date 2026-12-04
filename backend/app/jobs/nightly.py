"""Nightly job: pre-compute next-day recommendations for active users."""

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..db import SessionLocal
from ..models import Exam, User
from ..services.llm import LLMClient
from ..services.recommender import generate_recommendation
from ..services.stats import local_today

logger = logging.getLogger("app.nightly")


def seconds_until_next_run(at_utc: str, now: datetime | None = None) -> float:
    """Seconds from ``now`` until the next UTC ``HH:MM`` occurrence."""
    hour, minute = (int(part) for part in at_utc.split(":"))
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"invalid nightly time: {at_utc!r}")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= current:
        target += timedelta(days=1)
    return (target - current).total_seconds()


def run_nightly(
    use_llm: bool = True,
    target_date: date | None = None,
    llm: LLMClient | None = None,
    db: OrmSession | None = None,
) -> int:
    """Generate tomorrow's recommendations. Returns the number of users processed."""
    owns_session = db is None
    session = db or SessionLocal()
    client = llm or LLMClient()
    processed = 0
    try:
        users = session.scalars(select(User)).all()
        for user in users:
            has_exam = session.scalar(
                select(Exam.id).where(Exam.user_id == user.id).limit(1)
            )
            if has_exam is None:
                continue
            day = target_date or local_today(user.timezone)
            generate_recommendation(session, user, day, client, use_llm=use_llm)
            processed += 1
        logger.info("nightly recommendations generated for %s users", processed)
        return processed
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":  # pragma: no cover
    run_nightly()

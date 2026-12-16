"""Daily job: pre-generate today's goal-driven practices for every user."""

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..db import SessionLocal
from ..models import Exam, User
from ..services.daily import (
    active_goals,
    ensure_daily_practice,
    product_today,
)
from ..services.llm import LLMClient

logger = logging.getLogger("app.daily_practice")


def run_daily_practice(
    target_date: date | None = None,
    db: OrmSession | None = None,
    llm: LLMClient | None = None,
) -> int:
    """Generate missing practices for all users' active goals on a date.

    Returns the number of goals that now have a practice row (including ones
    already cached). Failures are logged per goal and never raise.
    """
    owns_session = db is None
    session = db or SessionLocal()
    client = llm or LLMClient()
    day = target_date or product_today()
    ready = 0
    try:
        user_ids = session.scalars(
            select(Exam.user_id).where(Exam.exam_date >= day).distinct()
        ).all()
        for user_id in user_ids:
            user = session.get(User, user_id)
            if user is None:
                continue
            for exam in active_goals(session, user, day):
                practice = ensure_daily_practice(session, user, exam, day, client)
                if practice is None:
                    logger.warning(
                        "daily practice unavailable for user=%s exam=%s date=%s",
                        user.id,
                        exam.id,
                        day,
                    )
                    continue
                ready += 1
        logger.info("daily practices ready for %s goals on %s", ready, day)
        return ready
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":  # pragma: no cover
    run_daily_practice()

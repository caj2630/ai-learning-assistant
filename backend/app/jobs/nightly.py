"""Nightly job: pre-compute next-day recommendations for active users."""

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..db import SessionLocal
from ..models import Exam, User
from ..services.llm import LLMClient
from ..services.recommender import generate_recommendation
from ..services.stats import local_today

logger = logging.getLogger("app.nightly")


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

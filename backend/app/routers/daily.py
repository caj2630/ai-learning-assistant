"""Daily practice routes: goal-driven exercises for the signed-in user."""

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy.orm import Session as OrmSession

from ..db import get_db
from ..deps import get_current_user
from ..models import DailyPractice, User
from ..schemas import (
    CitationOut,
    DailyGoalOut,
    DailyPracticeListOut,
    DailyPracticeOut,
)
from ..services.daily import active_goals, ensure_daily_practice, product_today
from ..services.llm import LLMClient, get_llm_client

router = APIRouter(tags=["daily"])


def _to_practice_out(practice: DailyPractice) -> DailyPracticeOut:
    references: list[CitationOut] = []
    for entry in (practice.meta or {}).get("references", []):
        try:
            references.append(CitationOut.model_validate(entry))
        except ValidationError:
            continue
    return DailyPracticeOut(
        title=practice.title,
        body=practice.body,
        answer=practice.answer,
        explanation=practice.explanation,
        subject_id=practice.subject_id,
        subject_name=practice.subject_name,
        generated_by=practice.generated_by,
        source_name=practice.source_name,
        source_url=practice.source_url,
        license=practice.license,
        references=references,
    )


@router.get("/daily/practice", response_model=DailyPracticeListOut)
def today_practice(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> DailyPracticeListOut:
    today = product_today()
    goals: list[DailyGoalOut] = []
    for exam in active_goals(db, user, today):
        practice = ensure_daily_practice(db, user, exam, today, llm)
        goals.append(
            DailyGoalOut(
                exam_id=exam.id,
                goal_name=exam.name,
                exam_date=exam.exam_date,
                days_left=(exam.exam_date - today).days,
                practice=_to_practice_out(practice) if practice is not None else None,
            )
        )
    return DailyPracticeListOut(date=today, goals=goals)

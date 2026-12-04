"""Deterministic recommendation engine; the LLM only writes the reasons."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..models import Exam, PlanTask, Recommendation, StudyLog, User, utcnow
from ..schemas import RecommendationItem
from .llm import LLMClient, LLMError

PHASE_WEIGHT = {"基础": 5.0, "强化": 10.0, "冲刺": 15.0}


def _latest_mastery(db: OrmSession, user_id: int, task_ids: list[int]) -> dict[int, int]:
    if not task_ids:
        return {}
    rows = db.execute(
        select(StudyLog.task_id, StudyLog.mastery, StudyLog.updated_at)
        .where(
            StudyLog.user_id == user_id,
            StudyLog.task_id.in_(task_ids),
            StudyLog.mastery.is_not(None),
        )
        .order_by(StudyLog.updated_at)
    ).all()
    result: dict[int, int] = {}
    for task_id, mastery, _ in rows:
        if task_id is not None and mastery is not None:
            result[task_id] = mastery
    return result


def score_task(task: PlanTask, today: date, mastery: int | None) -> float:
    score = 0.0
    if task.scheduled_date < today:
        score += 100.0
    elif task.scheduled_date == today:
        score += 80.0
    else:
        remaining = (task.scheduled_date - today).days
        score += max(0.0, 30.0 - remaining)

    if mastery is None:
        score += 20.0
    elif mastery <= 2:
        score += 40.0
    elif mastery == 3:
        score += 15.0

    score += PHASE_WEIGHT.get(task.phase, 5.0)
    score -= min(task.skip_count, 3) * 60.0
    score -= task.position * 0.01
    return score


def rank_tasks(
    db: OrmSession, user: User, exam: Exam, today: date, limit: int = 5
) -> list[PlanTask]:
    tasks = db.scalars(
        select(PlanTask).where(
            PlanTask.exam_id == exam.id, PlanTask.status == "pending"
        )
    ).all()
    mastery = _latest_mastery(db, user.id, [t.id for t in tasks])
    scored = [(t, score_task(t, today, mastery.get(t.id))) for t in tasks]
    scored.sort(key=lambda pair: (-pair[1], pair[0].scheduled_date, pair[0].id))
    return [task for task, _ in scored[:limit]]


def rank_user_tasks(
    db: OrmSession, user: User, today: date, limit: int = 8
) -> list[PlanTask]:
    """Rank every pending task across all of the user's exams, globally."""
    tasks = db.scalars(
        select(PlanTask)
        .join(Exam, Exam.id == PlanTask.exam_id)
        .where(Exam.user_id == user.id, PlanTask.status == "pending")
    ).all()
    mastery = _latest_mastery(db, user.id, [t.id for t in tasks])
    scored = [(t, score_task(t, today, mastery.get(t.id))) for t in tasks]
    scored.sort(key=lambda pair: (-pair[1], pair[0].scheduled_date, pair[0].id))
    return [task for task, _ in scored[:limit]]


def fallback_reason(task: PlanTask, today: date) -> str:
    if task.scheduled_date < today:
        return "该任务已逾期，优先补上可避免进度滞后。"
    if task.scheduled_date == today:
        return "这是今天的计划任务，按计划推进即可。"
    return f"计划安排在 {task.scheduled_date}，提前预习有助于巩固。"


def build_items(
    selected: list[PlanTask], reasons: dict[int, str], today: date
) -> list[RecommendationItem]:
    items: list[RecommendationItem] = []
    for task in selected:
        items.append(
            RecommendationItem(
                task_id=task.id,
                title=task.title,
                reason=reasons.get(task.id) or fallback_reason(task, today),
                scheduled_date=task.scheduled_date,
                status="active",
            )
        )
    return items


def generate_recommendation(
    db: OrmSession,
    user: User,
    today: date,
    llm: LLMClient,
    use_llm: bool = True,
) -> Recommendation:
    exams = db.scalars(select(Exam).where(Exam.user_id == user.id)).all()
    if not exams:
        selected: list[PlanTask] = []
    else:
        selected = rank_user_tasks(db, user, today)

    reasons: dict[int, str] = {}
    generated_by = "rules"
    if use_llm and selected:
        try:
            reasons = llm.generate_reasons(
                [
                    {
                        "task_id": task.id,
                        "title": task.title,
                        "phase": task.phase,
                        "scheduled_date": task.scheduled_date.isoformat(),
                    }
                    for task in selected
                ]
            )
            generated_by = "llm"
        except LLMError:
            reasons = {}

    items = build_items(selected, reasons, today)
    payload = {
        "items": [item.model_dump(mode="json") for item in items],
        "generated_by": generated_by,
    }

    existing = db.scalar(
        select(Recommendation).where(
            Recommendation.user_id == user.id, Recommendation.for_date == today
        )
    )
    if existing is not None:
        existing.payload = payload
        existing.status = "active"
        db.commit()
        db.refresh(existing)
        return existing

    recommendation = Recommendation(
        user_id=user.id,
        for_date=today,
        payload=payload,
        status="active",
        created_at=utcnow(),
    )
    db.add(recommendation)
    db.commit()
    db.refresh(recommendation)
    return recommendation


def get_or_create_today(
    db: OrmSession, user: User, today: date, llm: LLMClient
) -> Recommendation:
    existing = db.scalar(
        select(Recommendation).where(
            Recommendation.user_id == user.id, Recommendation.for_date == today
        )
    )
    if existing is not None:
        return existing
    return generate_recommendation(db, user, today, llm)


def recommendation_items(recommendation: Recommendation) -> list[RecommendationItem]:
    return [RecommendationItem.model_validate(item) for item in recommendation.payload.get("items", [])]

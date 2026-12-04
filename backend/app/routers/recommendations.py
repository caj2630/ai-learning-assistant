"""Daily recommendation routes."""

from copy import deepcopy

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as OrmSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Exam, PlanTask, Recommendation, User
from ..schemas import RecommendationActionIn, RecommendationItem, RecommendationOut
from ..services.llm import LLMClient, get_llm_client
from ..services.recommender import get_or_create_today
from ..services.stats import local_today

router = APIRouter(tags=["recommendation"])


def _to_out(rec: Recommendation) -> RecommendationOut:
    items = [RecommendationItem.model_validate(i) for i in rec.payload.get("items", [])]
    return RecommendationOut(
        id=rec.id,
        for_date=rec.for_date,
        items=items,
        generated_by=rec.payload.get("generated_by", "rules"),
    )


def _owned_recommendation(
    db: OrmSession, user: User, rec_id: int
) -> Recommendation:
    rec = db.get(Recommendation, rec_id)
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="推荐不存在")
    if rec.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return rec


def _owned_task(db: OrmSession, user: User, task_id: int) -> PlanTask | None:
    task = db.get(PlanTask, task_id)
    if task is None:
        return None
    exam = db.get(Exam, task.exam_id)
    if exam is None or exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return task


@router.get("/recommendations/today", response_model=RecommendationOut)
def today(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> RecommendationOut:
    rec = get_or_create_today(db, user, local_today(user.timezone), llm)
    return _to_out(rec)


@router.post("/recommendations/{rec_id}/adopt", response_model=RecommendationOut)
def adopt(
    rec_id: int,
    payload: RecommendationActionIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> RecommendationOut:
    rec = _owned_recommendation(db, user, rec_id)
    items = deepcopy(rec.payload.get("items", []))
    target = next(
        (item for item in items if item.get("task_id") == payload.task_id), None
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="推荐项不存在")

    task = _owned_task(db, user, payload.task_id)
    if task is not None and task.status == "pending":
        task.scheduled_date = local_today(user.timezone)

    target["status"] = "adopted"
    rec.payload = {**rec.payload, "items": items}
    db.commit()
    db.refresh(rec)
    return _to_out(rec)


@router.post("/recommendations/{rec_id}/skip", response_model=RecommendationOut)
def skip(
    rec_id: int,
    payload: RecommendationActionIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> RecommendationOut:
    rec = _owned_recommendation(db, user, rec_id)
    items = deepcopy(rec.payload.get("items", []))
    target = next(
        (item for item in items if item.get("task_id") == payload.task_id), None
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="推荐项不存在")

    task = _owned_task(db, user, payload.task_id)
    if task is not None:
        task.skip_count += 1

    target["status"] = "skipped"
    rec.payload = {**rec.payload, "items": items}
    db.commit()
    db.refresh(rec)
    return _to_out(rec)

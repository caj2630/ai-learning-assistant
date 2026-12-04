"""Study log routes: check-in, duration, mastery and history."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Exam, PlanTask, StudyLog, User, utcnow
from ..schemas import CheckinStateOut, LogIn, LogOut
from ..services.stats import local_today

router = APIRouter(tags=["log"])


def _owned_task(db: OrmSession, user: User, task_id: int) -> PlanTask:
    task = db.get(PlanTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    exam = db.get(Exam, task.exam_id)
    if exam is None or exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return task


def _find_log(
    db: OrmSession, user_id: int, task_id: int | None, log_date: date
) -> StudyLog | None:
    stmt = select(StudyLog).where(
        StudyLog.user_id == user_id, StudyLog.log_date == log_date
    )
    if task_id is None:
        stmt = stmt.where(StudyLog.task_id.is_(None))
    else:
        stmt = stmt.where(StudyLog.task_id == task_id)
    return db.scalar(stmt)


@router.post("/logs", response_model=LogOut)
def create_log(
    payload: LogIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> StudyLog:
    log_date = payload.log_date or local_today(user.timezone)

    task: PlanTask | None = None
    if payload.task_id is not None:
        task = _owned_task(db, user, payload.task_id)

    log = _find_log(db, user.id, payload.task_id, log_date)
    if log is None:
        log = StudyLog(user_id=user.id, task_id=payload.task_id, log_date=log_date)
        db.add(log)

    if payload.completed is not None:
        log.completed = payload.completed
        if payload.completed:
            log.completed_at = utcnow()
            if task is not None:
                task.status = "done"
        else:
            log.completed_at = None
            if task is not None:
                task.status = "pending"

    if payload.duration_minutes is not None:
        log.duration_minutes = payload.duration_minutes
    if payload.mastery is not None:
        log.mastery = payload.mastery
    if payload.note is not None:
        log.note = payload.note

    db.commit()
    db.refresh(log)
    return log


@router.get("/logs", response_model=list[LogOut])
def list_logs(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> list[StudyLog]:
    stmt = select(StudyLog).where(StudyLog.user_id == user.id)
    if date_from is not None:
        stmt = stmt.where(StudyLog.log_date >= date_from)
    if date_to is not None:
        stmt = stmt.where(StudyLog.log_date <= date_to)
    return list(db.scalars(stmt.order_by(StudyLog.log_date, StudyLog.id)).all())


@router.get("/logs/checkin", response_model=CheckinStateOut)
def checkin_state(
    on: date | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> CheckinStateOut:
    target = on or local_today(user.timezone)
    exists = db.scalar(
        select(StudyLog).where(
            StudyLog.user_id == user.id,
            StudyLog.log_date == target,
            StudyLog.completed.is_(True),
        )
    )
    return CheckinStateOut(log_date=target, checked_in=exists is not None)

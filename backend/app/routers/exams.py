"""Study plan routes: exams, subjects, chapters, plan tasks, AI generation."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as OrmSession

from ..db import get_db
from ..deps import get_current_user
from ..models import Chapter, Exam, PlanTask, Subject, User
from ..schemas import (
    ChapterIn,
    ChapterOut,
    ExamDetailOut,
    ExamIn,
    ExamOut,
    PlanDraft,
    PlanGenerateOut,
    PlanOut,
    PlanTaskIn,
    PlanTaskOut,
    PlanTaskUpdate,
    SubjectIn,
    SubjectOut,
)
from ..services.llm import LLMClient, LLMError, get_llm_client
from ..services.stats import local_today

router = APIRouter(tags=["plan"])


# ---------------------------------------------------------------------------
# Ownership helpers
# ---------------------------------------------------------------------------
def _owned_exam(db: OrmSession, user: User, exam_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="考试不存在")
    if exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return exam


def _owned_subject(db: OrmSession, user: User, subject_id: int) -> tuple[Subject, Exam]:
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="科目不存在")
    exam = db.get(Exam, subject.exam_id)
    if exam is None or exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return subject, exam


def _owned_chapter(
    db: OrmSession, user: User, chapter_id: int
) -> tuple[Chapter, Subject, Exam]:
    chapter = db.get(Chapter, chapter_id)
    if chapter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="章节不存在")
    subject = db.get(Subject, chapter.subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="科目不存在")
    exam = db.get(Exam, subject.exam_id)
    if exam is None or exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return chapter, subject, exam


def _owned_task(db: OrmSession, user: User, task_id: int) -> PlanTask:
    task = db.get(PlanTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    exam = db.get(Exam, task.exam_id)
    if exam is None or exam.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该资源")
    return task


def _validate_task_refs(
    db: OrmSession,
    exam: Exam,
    subject_id: int | None,
    chapter_id: int | None,
) -> None:
    """Reject subject/chapter references that do not belong to ``exam``.

    ``exam`` is already ownership-checked by the caller, so matching on
    ``exam_id`` is enough to keep references inside the user's own data.
    """
    if subject_id is not None:
        subject = db.get(Subject, subject_id)
        if subject is None or subject.exam_id != exam.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="科目不属于该考试"
            )

    if chapter_id is not None:
        chapter = db.get(Chapter, chapter_id)
        if chapter is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="章节不存在"
            )
        chapter_subject = db.get(Subject, chapter.subject_id)
        if chapter_subject is None or chapter_subject.exam_id != exam.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="章节不属于该考试"
            )
        if subject_id is not None and chapter.subject_id != subject_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="章节不属于该科目"
            )


def _plan_out(db: OrmSession, exam_id: int) -> PlanOut:
    tasks = db.scalars(
        select(PlanTask)
        .where(PlanTask.exam_id == exam_id)
        .order_by(PlanTask.scheduled_date, PlanTask.position, PlanTask.id)
    ).all()
    return PlanOut(exam_id=exam_id, tasks=[PlanTaskOut.model_validate(t) for t in tasks])


# ---------------------------------------------------------------------------
# Exams
# ---------------------------------------------------------------------------
@router.post("/exams", response_model=ExamOut, status_code=status.HTTP_201_CREATED)
def create_exam(
    payload: ExamIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Exam:
    if payload.exam_date < local_today(user.timezone):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="考试日期不能早于今天"
        )
    exam = Exam(
        user_id=user.id,
        name=payload.name,
        exam_date=payload.exam_date,
        daily_minutes=payload.daily_minutes,
    )
    db.add(exam)
    db.commit()
    db.refresh(exam)
    return exam


@router.get("/exams", response_model=list[ExamOut])
def list_exams(
    user: User = Depends(get_current_user), db: OrmSession = Depends(get_db)
) -> list[Exam]:
    return list(
        db.scalars(
            select(Exam).where(Exam.user_id == user.id).order_by(Exam.exam_date, Exam.id)
        ).all()
    )


@router.get("/exams/{exam_id}", response_model=ExamDetailOut)
def get_exam(
    exam_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ExamDetailOut:
    exam = _owned_exam(db, user, exam_id)
    subjects = db.scalars(
        select(Subject)
        .where(Subject.exam_id == exam.id)
        .order_by(Subject.position, Subject.id)
    ).all()
    subject_outs: list[SubjectOut] = []
    for subject in subjects:
        chapters = db.scalars(
            select(Chapter)
            .where(Chapter.subject_id == subject.id)
            .order_by(Chapter.position, Chapter.id)
        ).all()
        subject_outs.append(
            SubjectOut(
                id=subject.id,
                exam_id=subject.exam_id,
                name=subject.name,
                position=subject.position,
                chapters=[ChapterOut.model_validate(c) for c in chapters],
            )
        )
    return ExamDetailOut(
        id=exam.id,
        name=exam.name,
        exam_date=exam.exam_date,
        daily_minutes=exam.daily_minutes,
        created_at=exam.created_at,
        subjects=subject_outs,
    )


@router.put("/exams/{exam_id}", response_model=ExamOut)
def update_exam(
    exam_id: int,
    payload: ExamIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Exam:
    exam = _owned_exam(db, user, exam_id)
    if payload.exam_date < local_today(user.timezone):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="考试日期不能早于今天"
        )
    exam.name = payload.name
    exam.exam_date = payload.exam_date
    exam.daily_minutes = payload.daily_minutes
    db.commit()
    db.refresh(exam)
    return exam


@router.delete("/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(
    exam_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    exam = _owned_exam(db, user, exam_id)
    db.delete(exam)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Subjects & chapters
# ---------------------------------------------------------------------------
@router.post(
    "/exams/{exam_id}/subjects",
    response_model=SubjectOut,
    status_code=status.HTTP_201_CREATED,
)
def create_subject(
    exam_id: int,
    payload: SubjectIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> SubjectOut:
    exam = _owned_exam(db, user, exam_id)
    subject = Subject(exam_id=exam.id, name=payload.name, position=payload.position)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return SubjectOut.model_validate(subject)


@router.put("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: int,
    payload: SubjectIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> SubjectOut:
    subject, _exam = _owned_subject(db, user, subject_id)
    subject.name = payload.name
    subject.position = payload.position
    db.commit()
    db.refresh(subject)
    return SubjectOut.model_validate(subject)


@router.delete("/subjects/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    subject, _exam = _owned_subject(db, user, subject_id)
    db.delete(subject)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/subjects/{subject_id}/chapters",
    response_model=ChapterOut,
    status_code=status.HTTP_201_CREATED,
)
def create_chapter(
    subject_id: int,
    payload: ChapterIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ChapterOut:
    subject, _exam = _owned_subject(db, user, subject_id)
    chapter = Chapter(
        subject_id=subject.id, name=payload.name, position=payload.position
    )
    db.add(chapter)
    db.commit()
    db.refresh(chapter)
    return ChapterOut.model_validate(chapter)


@router.put("/chapters/{chapter_id}", response_model=ChapterOut)
def update_chapter(
    chapter_id: int,
    payload: ChapterIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ChapterOut:
    chapter, _subject, _exam = _owned_chapter(db, user, chapter_id)
    chapter.name = payload.name
    chapter.position = payload.position
    db.commit()
    db.refresh(chapter)
    return ChapterOut.model_validate(chapter)


@router.delete("/chapters/{chapter_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chapter(
    chapter_id: int,
    confirm: bool = False,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    chapter, _subject, exam = _owned_chapter(db, user, chapter_id)
    references = db.scalar(
        select(func.count())
        .select_from(PlanTask)
        .where(PlanTask.chapter_id == chapter.id, PlanTask.exam_id == exam.id)
    )
    if references and not confirm:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"该章节被 {references} 个计划任务引用，确认后将一并删除这些任务",
        )
    if references:
        # spec：确认后一并移除引用该章节的计划任务（打卡记录保留，task_id 置空）
        db.execute(
            delete(PlanTask).where(
                PlanTask.chapter_id == chapter.id, PlanTask.exam_id == exam.id
            )
        )
    db.delete(chapter)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Plan tasks
# ---------------------------------------------------------------------------
@router.get("/exams/{exam_id}/plan", response_model=PlanOut)
def get_plan(
    exam_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> PlanOut:
    exam = _owned_exam(db, user, exam_id)
    return _plan_out(db, exam.id)


@router.post(
    "/exams/{exam_id}/plan/tasks",
    response_model=PlanTaskOut,
    status_code=status.HTTP_201_CREATED,
)
def create_task(
    exam_id: int,
    payload: PlanTaskIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> PlanTaskOut:
    exam = _owned_exam(db, user, exam_id)
    _validate_task_refs(db, exam, payload.subject_id, payload.chapter_id)
    task = PlanTask(
        exam_id=exam.id,
        subject_id=payload.subject_id,
        chapter_id=payload.chapter_id,
        phase=payload.phase,
        scheduled_date=payload.scheduled_date,
        title=payload.title,
        est_minutes=payload.est_minutes,
        position=payload.position,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return PlanTaskOut.model_validate(task)


@router.put("/plan/tasks/{task_id}", response_model=PlanTaskOut)
def update_task(
    task_id: int,
    payload: PlanTaskUpdate,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> PlanTaskOut:
    task = _owned_task(db, user, task_id)
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in {"pending", "done"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="状态取值非法"
        )
    if "subject_id" in data or "chapter_id" in data:
        exam = db.get(Exam, task.exam_id)
        _validate_task_refs(
            db, exam, data.get("subject_id"), data.get("chapter_id")
        )
    for field, value in data.items():
        setattr(task, field, value)
    db.commit()
    db.refresh(task)
    return PlanTaskOut.model_validate(task)


@router.delete("/plan/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    task = _owned_task(db, user, task_id)
    db.delete(task)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# AI generation & apply
# ---------------------------------------------------------------------------
@router.post("/exams/{exam_id}/plan/generate", response_model=PlanGenerateOut)
def generate_plan(
    exam_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> PlanGenerateOut:
    exam = _owned_exam(db, user, exam_id)
    today = local_today(user.timezone)
    days_remaining = max(0, (exam.exam_date - today).days)
    subject_names = [
        s.name
        for s in db.scalars(select(Subject).where(Subject.exam_id == exam.id)).all()
    ]
    context = {
        "exam_name": exam.name,
        "exam_date": exam.exam_date.isoformat(),
        "daily_minutes": exam.daily_minutes,
        "days_remaining": days_remaining,
        "subjects": subject_names,
    }
    try:
        draft = llm.generate_plan(context)
    except LLMError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI 生成失败，请重试或手工创建：{exc}",
        ) from exc
    return PlanGenerateOut(draft=draft)


def _resolve_chapter(
    db: OrmSession, subject: Subject, chapter_name: str | None
) -> Chapter | None:
    if not chapter_name:
        return None
    return db.scalar(
        select(Chapter).where(
            Chapter.subject_id == subject.id, Chapter.name == chapter_name
        )
    )


@router.post("/exams/{exam_id}/plan/apply", response_model=PlanOut)
def apply_plan(
    exam_id: int,
    draft: PlanDraft,
    replace: bool = False,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> PlanOut:
    exam = _owned_exam(db, user, exam_id)
    today = local_today(user.timezone)
    days_remaining = max(0, (exam.exam_date - today).days)

    if replace:
        db.execute(delete(PlanTask).where(PlanTask.exam_id == exam.id))

    subject_map: dict[str, Subject] = {
        s.name: s
        for s in db.scalars(select(Subject).where(Subject.exam_id == exam.id)).all()
    }
    for order, draft_subject in enumerate(draft.subjects):
        subject = subject_map.get(draft_subject.name)
        if subject is None:
            subject = Subject(
                exam_id=exam.id, name=draft_subject.name, position=order
            )
            db.add(subject)
            db.flush()
            subject_map[draft_subject.name] = subject
        for chapter_order, draft_chapter in enumerate(draft_subject.chapters):
            exists = db.scalar(
                select(Chapter).where(
                    Chapter.subject_id == subject.id,
                    Chapter.name == draft_chapter.name,
                )
            )
            if exists is None:
                db.add(
                    Chapter(
                        subject_id=subject.id,
                        name=draft_chapter.name,
                        position=chapter_order,
                    )
                )
                db.flush()

    for order, draft_task in enumerate(draft.tasks):
        subject = subject_map[draft_task.subject]
        chapter = _resolve_chapter(db, subject, draft_task.chapter)
        offset = min(draft_task.day_offset, days_remaining)
        db.add(
            PlanTask(
                exam_id=exam.id,
                subject_id=subject.id,
                chapter_id=chapter.id if chapter else None,
                phase=draft_task.phase,
                scheduled_date=today + timedelta(days=offset),
                title=draft_task.title,
                est_minutes=draft_task.est_minutes,
                position=order,
            )
        )

    db.commit()
    return _plan_out(db, exam.id)


# ---------------------------------------------------------------------------
# Reschedule
# ---------------------------------------------------------------------------
def _reschedule_changes(
    db: OrmSession, exam: Exam, today
) -> tuple[list[dict], dict[int, PlanTask]]:
    pending = db.scalars(
        select(PlanTask)
        .where(PlanTask.exam_id == exam.id, PlanTask.status == "pending")
        .order_by(PlanTask.scheduled_date, PlanTask.position, PlanTask.id)
    ).all()
    days_remaining = max(1, (exam.exam_date - today).days + 1)
    daily = max(1, exam.daily_minutes)
    changes: list[dict] = []
    mapping: dict[int, PlanTask] = {}
    cumulative = 0
    for task in pending:
        day_index = min(days_remaining - 1, cumulative // daily)
        changes.append(
            {
                "task_id": task.id,
                "scheduled_date": (today + timedelta(days=day_index)).isoformat(),
            }
        )
        mapping[task.id] = task
        cumulative += task.est_minutes
    return changes, mapping


@router.post("/exams/{exam_id}/plan/reschedule")
def reschedule(
    exam_id: int,
    confirm: bool = False,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict:
    exam = _owned_exam(db, user, exam_id)
    today = local_today(user.timezone)
    changes, mapping = _reschedule_changes(db, exam, today)
    if confirm:
        for change in changes:
            mapping[change["task_id"]].scheduled_date = date.fromisoformat(
                change["scheduled_date"]
            )
        db.commit()
    return {"changes": changes, "applied": confirm}

"""Chat context assembly and the rule-based fallback reply."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..models import Exam, PlanTask, StudyLog, User
from .stats import compute_dashboard

# How many task titles are handed to the model; keeps the prompt bounded.
TASK_SAMPLE_LIMIT = 12
OVERDUE_SAMPLE_LIMIT = 8
LOW_MASTERY_LIMIT = 5


def _task_brief(task: PlanTask) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "phase": task.phase,
        "scheduled_date": task.scheduled_date.isoformat(),
        "est_minutes": task.est_minutes,
        "status": task.status,
    }


def build_context(db: OrmSession, user: User, today: date) -> dict:
    """Snapshot of the student's data that grounds the assistant's answers."""
    dashboard = compute_dashboard(db, user, today)

    exams = db.scalars(select(Exam).where(Exam.user_id == user.id)).all()
    exam_briefs = [
        {
            "name": exam.name,
            "exam_date": exam.exam_date.isoformat(),
            "days_left": (exam.exam_date - today).days,
            "daily_minutes": exam.daily_minutes,
        }
        for exam in exams
    ]

    tasks = list(
        db.scalars(
            select(PlanTask)
            .join(Exam, Exam.id == PlanTask.exam_id)
            .where(Exam.user_id == user.id)
        ).all()
    )
    today_tasks = [t for t in tasks if t.scheduled_date == today]
    overdue = sorted(
        (t for t in tasks if t.status == "pending" and t.scheduled_date < today),
        key=lambda t: (t.scheduled_date, t.id),
    )
    pending = [t for t in tasks if t.status == "pending"]

    low_mastery_rows = db.execute(
        select(StudyLog.task_id, StudyLog.mastery, StudyLog.updated_at)
        .where(
            StudyLog.user_id == user.id,
            StudyLog.mastery.is_not(None),
            StudyLog.mastery <= 3,
        )
        .order_by(StudyLog.updated_at.desc())
    ).all()
    titles = {t.id: t.title for t in tasks}
    low_mastery: list[dict] = []
    seen: set[int] = set()
    for task_id, mastery, _updated in low_mastery_rows:
        if task_id is None or task_id in seen or task_id not in titles:
            continue
        seen.add(task_id)
        low_mastery.append({"title": titles[task_id], "mastery": mastery})
        if len(low_mastery) >= LOW_MASTERY_LIMIT:
            break

    return {
        "today": today.isoformat(),
        "timezone": user.timezone,
        "exams": exam_briefs,
        "stats": {
            "streak_days": dashboard["streak_days"],
            "week_minutes": dashboard["week_minutes"],
            "total_minutes": dashboard["total_minutes"],
            "completion_rate": dashboard["completion_rate"],
            "today_total": dashboard["today"]["total"],
            "today_completed": dashboard["today"]["completed"],
        },
        "subjects": [
            {
                "name": item["name"],
                "total": item["total"],
                "completed": item["completed"],
                "progress": item["progress"],
            }
            for item in dashboard["subjects"]
        ],
        "today_tasks": [_task_brief(t) for t in today_tasks[:TASK_SAMPLE_LIMIT]],
        "overdue_tasks": [_task_brief(t) for t in overdue[:OVERDUE_SAMPLE_LIMIT]],
        "overdue_count": len(overdue),
        "pending_count": len(pending),
        "low_mastery_tasks": low_mastery,
    }


def fallback_reply(context: dict) -> str:
    """Deterministic answer used when the model is unavailable.

    It cannot answer arbitrary questions, so it reports what the data says and
    says plainly that the AI service is unavailable.
    """
    stats = context["stats"]
    exams = context["exams"]
    lines = ["AI 服务暂时不可用，先按你的数据给个判断："]

    if not exams:
        lines.append("- 你还没有创建考试，先到「学习计划」建一场考试并生成计划。")
        return "\n".join(lines)

    nearest = min(exams, key=lambda e: e["days_left"])
    if nearest["days_left"] >= 0:
        lines.append(
            f"- 最近一场是「{nearest['name']}」，还有 {nearest['days_left']} 天。"
        )
    else:
        lines.append(f"- 「{nearest['name']}」的考试日期已过，注意调整计划。")

    if context["overdue_count"]:
        titles = "、".join(t["title"] for t in context["overdue_tasks"][:3])
        lines.append(f"- 有 {context['overdue_count']} 个逾期任务没补，优先处理：{titles}。")
    elif context["today_tasks"]:
        todo = [t["title"] for t in context["today_tasks"] if t["status"] != "done"]
        if todo:
            lines.append(f"- 今天还剩 {len(todo)} 个任务没完成，先做：{todo[0]}。")
        else:
            lines.append("- 今天的任务已经全部完成。")
    else:
        lines.append("- 今天没有安排任务，可以提前预习后面几天的内容。")

    weak = sorted(context["subjects"], key=lambda s: s["progress"])
    if weak and weak[0]["total"]:
        lines.append(
            f"- 进度最慢的是「{weak[0]['name']}」"
            f"（{weak[0]['completed']}/{weak[0]['total']}），今天可以多分配一些时间。"
        )

    if context["low_mastery_tasks"]:
        names = "、".join(t["title"] for t in context["low_mastery_tasks"][:3])
        lines.append(f"- 掌握度偏低的任务需要复习：{names}。")

    lines.append(
        f"- 本周已学 {stats['week_minutes']} 分钟，连续打卡 {stats['streak_days']} 天。"
    )
    lines.append("配置好模型密钥后可以在这里直接提问。")
    return "\n".join(lines)

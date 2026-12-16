"""Daily practice: goal-driven exercises backed by sources or the LLM.

Source-specific details (GitHub URLs, parsing) stay in the source adapter so
another source or track can be added without touching the model or router.
The global ``daily_contents`` pool caches source exercises per date; per-user,
per-goal exercises live in ``daily_practices``.
"""

import logging
import re
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..models import (
    Chapter,
    DailyContent,
    DailyPractice,
    Exam,
    PlanTask,
    Subject,
    User,
)
from .knowledge import build_reference_block, search
from .llm import LLMClient, LLMError
from .stats import local_today

logger = logging.getLogger("app.daily")

TRACK_PYTHON = "python"
PRODUCT_TIMEZONE = "Asia/Shanghai"
SOURCE_NAME = "Exercism"
SOURCE_LICENSE = "MIT"
_USER_AGENT = "ai-learning-assistant/0.1"
SOURCE_BASE_URL = "https://exercism.org/tracks/python/exercises"

_FENCE = re.compile(r"^\s*```")
_EXERCISM_FENCE = re.compile(r"^\s*~~~")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_TABLE_SEPARATOR = re.compile(r"^:?-{2,}:?$")
_BOLD_STAR = re.compile(r"\*\*(.+?)\*\*")
_BOLD_UNDERSCORE = re.compile(r"__(.+?)__")
_ITALIC_STAR = re.compile(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)")
_ITALIC_UNDERSCORE = re.compile(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)")
_INLINE_CODE = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_BLANK_RUN = re.compile(r"\n{3,}")


class DailyFetchError(Exception):
    """Raised when the upstream source cannot be fetched or parsed."""


def product_today() -> date:
    """The product's notion of "today" (Asia/Shanghai)."""
    return local_today(PRODUCT_TIMEZONE)


def _get(url: str) -> httpx.Response:
    settings = get_settings()
    headers = {"User-Agent": _USER_AGENT, "Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    try:
        response = httpx.get(
            url,
            headers=headers,
            timeout=settings.daily_practice_timeout_seconds,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise DailyFetchError(f"请求失败：{exc}") from exc
    if response.status_code != 200:
        raise DailyFetchError(f"请求失败：HTTP {response.status_code}")
    return response


def fetch_catalog() -> list[str]:
    """Return the sorted practice exercise slugs from the source repository."""
    settings = get_settings()
    url = (
        f"https://api.github.com/repos/{settings.daily_practice_repo}"
        "/contents/exercises/practice"
    )
    response = _get(url)
    try:
        items = response.json()
    except ValueError as exc:
        raise DailyFetchError("题库目录不是合法 JSON") from exc
    if not isinstance(items, list):
        raise DailyFetchError("题库目录结构异常")
    slugs = sorted(
        item["name"]
        for item in items
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    )
    if not slugs:
        raise DailyFetchError("题库为空")
    return slugs


def pick_for_date(slugs: list[str], for_date: date) -> str:
    """Deterministically pick one slug for a date (replayable for backfills)."""
    if not slugs:
        raise ValueError("slugs 不能为空")
    ordered = sorted(slugs)
    return ordered[for_date.toordinal() % len(ordered)]


def _raw_url(slug: str, path: str) -> str:
    settings = get_settings()
    return (
        f"https://raw.githubusercontent.com/{settings.daily_practice_repo}/main"
        f"/exercises/practice/{slug}/{path}"
    )


def _strip_inline(text: str) -> str:
    text = _INLINE_CODE.sub(r"\1", text)
    text = _LINK.sub(r"\1 (\2)", text)
    text = _BOLD_STAR.sub(r"\1", text)
    text = _BOLD_UNDERSCORE.sub(r"\1", text)
    text = _ITALIC_STAR.sub(r"\1", text)
    text = _ITALIC_UNDERSCORE.sub(r"\1", text)
    return text


def normalize_body(markdown: str) -> str:
    """Turn exercise Markdown into readable plain text for the page.

    Removes heading markers, emphasis, inline-code backticks and code fences;
    renders table rows as ``cell | cell``; keeps code lines (and their
    indentation) verbatim.
    """
    lines: list[str] = []
    in_code = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if _FENCE.match(line):
            in_code = not in_code
            lines.append("")
            continue
        if in_code:
            lines.append(line)
            continue
        if _EXERCISM_FENCE.match(line):
            # Exercism callout blocks (~~~~exercism/note ... ~~~~): drop the
            # fence lines and keep the prose inside.
            lines.append("")
            continue
        stripped = line.strip()
        if not stripped:
            lines.append("")
            continue
        heading = _HEADING.match(line)
        if heading:
            lines.append(_strip_inline(heading.group(1)))
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if cells and all(_TABLE_SEPARATOR.match(cell) for cell in cells):
                continue
            lines.append(" | ".join(_strip_inline(cell) for cell in cells))
            continue
        lines.append(_strip_inline(line))
    text = "\n".join(lines)
    text = _BLANK_RUN.sub("\n\n", text)
    return text.strip()


def extract_title_and_body(markdown: str, slug: str) -> tuple[str, str]:
    """Derive the title from the slug and drop a leading H1 heading from the body.

    Exercism's instructions often open with a generic ``# Instructions`` heading,
    so the slug is the reliable title source (``two-fer`` -> ``Two Fer``).
    """
    lines = markdown.splitlines()
    title = slug.replace("-", " ").title()
    body_start = 0
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        heading = _HEADING.match(line)
        if heading and heading.group(1).strip():
            body_start = index + 1
        break
    body = normalize_body("\n".join(lines[body_start:]))
    return title[:200], body


def fetch_exercise(slug: str) -> dict:
    """Fetch one exercise's instructions and optional metadata snapshot."""
    instructions = _get(_raw_url(slug, ".docs/instructions.md")).text
    title, body = extract_title_and_body(instructions, slug)
    if not body:
        raise DailyFetchError(f"题面为空：{slug}")
    meta: dict = {}
    try:
        config = _get(_raw_url(slug, ".meta/config.json")).json()
    except (DailyFetchError, ValueError) as exc:
        # Optional metadata: a missing or broken config does not fail the day.
        logger.warning("daily practice metadata unavailable for %s: %s", slug, exc)
    else:
        if isinstance(config, dict):
            meta = config
    return {
        "slug": slug,
        "title": title,
        "body": body,
        "meta": meta,
        "source_url": f"{SOURCE_BASE_URL}/{slug}",
    }


def get_for_date(
    db: OrmSession, for_date: date, track: str = TRACK_PYTHON
) -> DailyContent | None:
    return db.scalar(
        select(DailyContent).where(
            DailyContent.track == track, DailyContent.for_date == for_date
        )
    )


def ensure_daily_content(
    db: OrmSession, for_date: date, track: str = TRACK_PYTHON
) -> DailyContent | None:
    """Fetch and store the exercise for a date; idempotent and failure-safe.

    Returns the existing row when the date is already populated, ``None`` when
    the source is unavailable (a failed fetch never writes partial content).
    """
    existing = get_for_date(db, for_date, track)
    if existing is not None:
        return existing
    try:
        slugs = fetch_catalog()
        slug = pick_for_date(slugs, for_date)
        exercise = fetch_exercise(slug)
    except (DailyFetchError, ValueError) as exc:
        logger.warning("daily practice fetch failed for %s: %s", for_date, exc)
        return None

    content = DailyContent(
        track=track,
        for_date=for_date,
        slug=exercise["slug"],
        title=exercise["title"],
        body=exercise["body"],
        meta=exercise["meta"],
        source_name=SOURCE_NAME,
        source_url=exercise["source_url"],
        license=SOURCE_LICENSE,
    )
    db.add(content)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return get_for_date(db, for_date, track)
    db.refresh(content)
    return content


# ---------------------------------------------------------------------------
# Goal-driven daily practice
# ---------------------------------------------------------------------------
def active_goals(
    db: OrmSession, user: User, today: date, limit: int | None = None
) -> list[Exam]:
    """Unexpired learning goals, nearest exam first, capped per user per day."""
    cap = limit if limit is not None else get_settings().daily_practice_max_goals
    if cap <= 0:
        return []
    return list(
        db.scalars(
            select(Exam)
            .where(Exam.user_id == user.id, Exam.exam_date >= today)
            .order_by(Exam.exam_date.asc(), Exam.id.asc())
            .limit(cap)
        ).all()
    )


def match_source(exam: Exam) -> str | None:
    """Map a learning goal to a source track; only Python exists today."""
    if "python" in exam.name.lower():
        return TRACK_PYTHON
    return None


def _goal_context(db: OrmSession, exam: Exam, today: date) -> dict:
    """Build the JSON-serialisable context the LLM generates a practice from."""
    subjects = list(
        db.scalars(
            select(Subject)
            .where(Subject.exam_id == exam.id)
            .order_by(Subject.position.asc(), Subject.id.asc())
        ).all()
    )
    subject_ids = [subject.id for subject in subjects]
    chapters = (
        list(
            db.scalars(
                select(Chapter)
                .where(Chapter.subject_id.in_(subject_ids))
                .order_by(Chapter.position.asc(), Chapter.id.asc())
            ).all()
        )
        if subject_ids
        else []
    )
    chapters_by_subject: dict[int, list[str]] = {subject.id: [] for subject in subjects}
    for chapter in chapters:
        chapters_by_subject.setdefault(chapter.subject_id, []).append(chapter.name)
    subjects_payload = [
        {"name": subject.name, "chapters": chapters_by_subject.get(subject.id, [])}
        for subject in subjects
    ]
    subject_names = {subject.id: subject.name for subject in subjects}

    tasks = list(
        db.scalars(
            select(PlanTask)
            .where(
                PlanTask.exam_id == exam.id,
                PlanTask.status == "pending",
                PlanTask.scheduled_date <= today,
            )
            .order_by(PlanTask.scheduled_date.asc(), PlanTask.id.asc())
            .limit(10)
        ).all()
    )
    due_tasks = [
        {
            "title": task.title,
            "subject": subject_names.get(task.subject_id) if task.subject_id else None,
            "scheduled_date": task.scheduled_date.isoformat(),
        }
        for task in tasks
    ]
    return {
        "goal": {
            "name": exam.name,
            "exam_date": exam.exam_date.isoformat(),
            "days_left": (exam.exam_date - today).days,
            "daily_minutes": exam.daily_minutes,
        },
        "subjects": subjects_payload,
        "due_tasks": due_tasks,
    }


def _retrieve_references(
    db: OrmSession, user: User, exam: Exam, subjects_payload: list[dict]
) -> tuple[str, list[dict]]:
    """Search the user's knowledge base for material related to the goal."""
    terms: list[str] = [exam.name]
    for subject in subjects_payload:
        terms.append(subject["name"])
        terms.extend(subject.get("chapters", []))
    query = " ".join(term for term in terms if term)
    try:
        hits = search(db, user, query, top_k=3)
        if not hits:
            return "", []
        return build_reference_block(db, hits)
    except Exception as exc:  # noqa: BLE001 - retrieval must never block generation
        logger.warning("daily practice knowledge retrieval failed: %s", exc)
        return "", []


def _find_subject(
    db: OrmSession, exam: Exam, name: str | None
) -> tuple[int | None, str | None]:
    """Match an LLM-suggested subject name to one of the goal's subjects."""
    if not name or not name.strip():
        return None, None
    target = name.strip()
    subject = db.scalar(
        select(Subject).where(Subject.exam_id == exam.id, Subject.name == target).limit(1)
    )
    if subject is not None:
        return subject.id, subject.name
    return None, target[:200]


def _source_practice(db: OrmSession, for_date: date) -> dict | None:
    content = ensure_daily_content(db, for_date)
    if content is None:
        return None
    return {
        "title": content.title,
        "body": content.body,
        "answer": None,
        "explanation": None,
        "subject_id": None,
        "subject_name": None,
        "generated_by": "source",
        "source_name": content.source_name,
        "source_url": content.source_url,
        "license": content.license,
        "meta": {"references": [], "slug": content.slug},
    }


def _llm_practice(
    db: OrmSession, user: User, exam: Exam, for_date: date, llm: LLMClient
) -> dict | None:
    context = _goal_context(db, exam, for_date)
    references, citations = _retrieve_references(db, user, exam, context["subjects"])
    try:
        draft = llm.generate_practice(context, references)
    except LLMError as exc:
        logger.warning(
            "daily practice generation failed for user=%s exam=%s: %s",
            user.id,
            exam.id,
            exc,
        )
        return None
    subject_id, subject_name = _find_subject(db, exam, draft.subject_name)
    return {
        "title": draft.title,
        "body": draft.body,
        "answer": draft.answer,
        "explanation": draft.explanation,
        "subject_id": subject_id,
        "subject_name": subject_name,
        "generated_by": "llm",
        "source_name": None,
        "source_url": None,
        "license": None,
        "meta": {"references": citations},
    }


def get_daily_practice(
    db: OrmSession, user_id: int, exam_id: int, for_date: date
) -> DailyPractice | None:
    return db.scalar(
        select(DailyPractice).where(
            DailyPractice.user_id == user_id,
            DailyPractice.exam_id == exam_id,
            DailyPractice.for_date == for_date,
        )
    )


def ensure_daily_practice(
    db: OrmSession,
    user: User,
    exam: Exam,
    for_date: date,
    llm: LLMClient,
) -> DailyPractice | None:
    """Return the cached practice for a goal/date, generating it if missing."""
    existing = get_daily_practice(db, user.id, exam.id, for_date)
    if existing is not None:
        return existing
    payload: dict | None = None
    if match_source(exam) == TRACK_PYTHON:
        payload = _source_practice(db, for_date)
    if payload is None:
        payload = _llm_practice(db, user, exam, for_date, llm)
    if payload is None:
        return None

    practice = DailyPractice(
        user_id=user.id,
        exam_id=exam.id,
        for_date=for_date,
        subject_id=payload["subject_id"],
        subject_name=payload["subject_name"],
        title=payload["title"],
        body=payload["body"],
        answer=payload["answer"],
        explanation=payload["explanation"],
        generated_by=payload["generated_by"],
        source_name=payload["source_name"],
        source_url=payload["source_url"],
        license=payload["license"],
        meta=payload["meta"],
    )
    db.add(practice)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return get_daily_practice(db, user.id, exam.id, for_date)
    db.refresh(practice)
    return practice


def ensure_daily_practices(
    db: OrmSession, user: User, today: date, llm: LLMClient
) -> list[tuple[Exam, DailyPractice | None]]:
    """Goal/practice pairs for every active goal of the user on ``today``."""
    results: list[tuple[Exam, DailyPractice | None]] = []
    for exam in active_goals(db, user, today):
        results.append((exam, ensure_daily_practice(db, user, exam, today, llm)))
    return results

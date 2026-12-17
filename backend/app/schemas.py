"""Pydantic request/response schemas."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _strength(cls, value: str) -> str:
        if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
            raise ValueError("密码需同时包含字母和数字")
        return value


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PasswordForgotIn(BaseModel):
    email: EmailStr


class PasswordResetIn(BaseModel):
    token: str = Field(min_length=10)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strength(cls, value: str) -> str:
        if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
            raise ValueError("密码需同时包含字母和数字")
        return value


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strength(cls, value: str) -> str:
        if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
            raise ValueError("密码需同时包含字母和数字")
        return value


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    timezone: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Study plan
# ---------------------------------------------------------------------------
class ExamIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    exam_date: date
    daily_minutes: int = Field(default=60, gt=0, le=1440)


class ExamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    exam_date: date
    daily_minutes: int
    created_at: datetime


class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    position: int = 0


class ChapterIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    position: int = 0


class ChapterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    name: str
    position: int


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exam_id: int
    name: str
    position: int
    chapters: list[ChapterOut] = []


class ExamDetailOut(ExamOut):
    subjects: list[SubjectOut] = []


class PlanTaskIn(BaseModel):
    subject_id: int | None = None
    chapter_id: int | None = None
    phase: str = Field(default="基础", max_length=20)
    scheduled_date: date
    title: str = Field(min_length=1, max_length=300)
    est_minutes: int = Field(default=30, gt=0, le=1440)
    position: int = 0


class PlanTaskUpdate(BaseModel):
    subject_id: int | None = None
    chapter_id: int | None = None
    phase: str | None = Field(default=None, max_length=20)
    scheduled_date: date | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    est_minutes: int | None = Field(default=None, gt=0, le=1440)
    position: int | None = None
    status: str | None = None


class PlanTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    exam_id: int
    subject_id: int | None
    chapter_id: int | None
    phase: str
    scheduled_date: date
    title: str
    est_minutes: int
    status: str
    position: int
    skip_count: int


class PlanOut(BaseModel):
    exam_id: int
    tasks: list[PlanTaskOut]


class DraftChapter(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class DraftSubject(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    chapters: list[DraftChapter] = []


class DraftTask(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    chapter: str | None = Field(default=None, max_length=200)
    phase: str = Field(default="基础", max_length=20)
    day_offset: int = Field(default=0, ge=0, le=3650)
    title: str = Field(min_length=1, max_length=300)
    est_minutes: int = Field(default=30, gt=0, le=1440)


class PlanDraft(BaseModel):
    subjects: list[DraftSubject]
    tasks: list[DraftTask]

    @model_validator(mode="after")
    def _non_empty(self) -> "PlanDraft":
        if not self.subjects:
            raise ValueError("计划至少需要一个科目")
        if not self.tasks:
            raise ValueError("计划至少需要一个任务")
        known = {s.name for s in self.subjects}
        for task in self.tasks:
            if task.subject not in known:
                raise ValueError(f"任务引用了未知科目：{task.subject}")
        return self


class PlanGenerateOut(BaseModel):
    draft: PlanDraft


class RescheduleChange(BaseModel):
    task_id: int
    scheduled_date: date


class ReschedulePreviewOut(BaseModel):
    changes: list[RescheduleChange]


# ---------------------------------------------------------------------------
# Study log
# ---------------------------------------------------------------------------
class LogIn(BaseModel):
    task_id: int | None = None
    log_date: date | None = None
    completed: bool | None = None
    duration_minutes: int | None = Field(default=None, ge=0, le=1440)
    mastery: int | None = Field(default=None, ge=1, le=5)
    note: str | None = Field(default=None, max_length=2000)


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int | None
    task_title: str | None = None
    log_date: date
    completed: bool
    duration_minutes: int | None
    mastery: int | None
    note: str | None
    completed_at: datetime | None


class CheckinStateOut(BaseModel):
    log_date: date
    checked_in: bool


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------
class RecommendationItem(BaseModel):
    task_id: int
    title: str
    reason: str
    scheduled_date: date | None = None
    status: str = "active"


class RecommendationOut(BaseModel):
    id: int
    for_date: date
    items: list[RecommendationItem]
    generated_by: str


class RecommendationActionIn(BaseModel):
    task_id: int


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
class TodayOverview(BaseModel):
    total: int
    completed: int
    pending: int
    recommendation_count: int


class SubjectProgress(BaseModel):
    subject_id: int
    name: str
    total: int
    completed: int
    progress: float


class TrendPoint(BaseModel):
    date: date
    minutes: int
    completed: int


class DashboardOut(BaseModel):
    today: TodayOverview
    streak_days: int
    total_minutes: int
    week_minutes: int
    completion_rate: float
    subjects: list[SubjectProgress]
    trend: list[TrendPoint]


# ---------------------------------------------------------------------------
# Weather (dashboard greeting card)
# ---------------------------------------------------------------------------
class WeatherOut(BaseModel):
    city: str
    temperature: float | None
    description: str
    icon: str
    available: bool


# ---------------------------------------------------------------------------
# AI chat
# ---------------------------------------------------------------------------
class CitationOut(BaseModel):
    """One knowledge-base source a reply was grounded on.

    Parent-child documents cite a whole section (``section_index`` /
    ``section_heading``); every other mode cites a single chunk.
    """

    document_id: int
    title: str
    chunk_index: int | None = None
    score: float | None = None
    section_index: int | None = None
    section_heading: str | None = None


class ChatMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    generated_by: str
    citations: list[CitationOut] = []
    # Token usage of the reply; all three are null when the provider reported
    # none, so the UI can tell "no usage" from "zero tokens".
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    created_at: datetime

    @field_validator("citations", mode="before")
    @classmethod
    def _null_citations_as_empty(cls, value: object) -> object:
        """Legacy rows have NULL here; serialise them as "no sources"."""
        return [] if value is None else value


class ChatConversationOut(BaseModel):
    """A conversation in the list; ``message_count`` comes from an aggregate."""

    id: int
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class ChatSendIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    # Every message belongs to exactly one conversation; missing it is a 422.
    conversation_id: int = Field(ge=1)
    # Opt out per message; retrieval is skipped entirely when false.
    use_knowledge: bool = True

    @field_validator("content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("消息内容不能为空")
        return stripped


class ChatReplyOut(BaseModel):
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut


# ---------------------------------------------------------------------------
# Knowledge base
# ---------------------------------------------------------------------------
class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source_type: str
    filename: str | None = None
    char_count: int
    chunk_count: int
    chunk_mode: str = "auto"
    chunk_preset: str | None = None
    revision: int = 1
    has_manual_edits: bool = False
    created_at: datetime


class KnowledgeChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    chunk_index: int
    content: str
    char_count: int
    section_index: int | None = None
    section_heading: str | None = None


class KnowledgeSectionOut(BaseModel):
    section_index: int
    section_heading: str | None = None
    chunks: list[KnowledgeChunkOut] = []


class KnowledgeDetailOut(KnowledgeDocumentOut):
    chunks: list[KnowledgeChunkOut] = []
    # Populated for parent-child documents; empty otherwise.
    sections: list[KnowledgeSectionOut] = []


class KnowledgeTextIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    chunk_mode: str | None = None
    chunk_preset: str | None = None

    @field_validator("title", "content")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("内容不能为空")
        return stripped


class ChunkEditIn(BaseModel):
    content: str
    revision: int = Field(ge=1)


class ChunkSplitIn(BaseModel):
    position: int = Field(ge=1)
    revision: int = Field(ge=1)


class ChunkMergeIn(BaseModel):
    left_index: int = Field(ge=0)
    right_index: int = Field(ge=0)
    revision: int = Field(ge=1)


class RechunkIn(BaseModel):
    chunk_mode: str | None = None
    chunk_preset: str | None = None
    confirm_discard_edits: bool = False
    revision: int = Field(ge=1)


class KnowledgeSearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    top_k: int | None = None
    document_ids: list[int] | None = None

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("查询内容不能为空")
        return stripped


class KnowledgeSearchHit(BaseModel):
    chunk_id: int
    document_id: int
    title: str
    chunk_index: int
    content: str
    score: float
    section_index: int | None = None
    section_heading: str | None = None


class KnowledgeSearchOut(BaseModel):
    query: str
    hits: list[KnowledgeSearchHit]


# ---------------------------------------------------------------------------
# Daily practice
# ---------------------------------------------------------------------------
class PracticeDraft(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=4000)
    answer: str = Field(min_length=1, max_length=2000)
    explanation: str = Field(min_length=1, max_length=4000)
    subject_name: str | None = Field(default=None, max_length=200)

    @field_validator("title", "body", "answer", "explanation")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("内容不能为空")
        return stripped


class DailyPracticeOut(BaseModel):
    title: str
    body: str
    answer: str | None = None
    explanation: str | None = None
    subject_id: int | None = None
    subject_name: str | None = None
    generated_by: str
    source_name: str | None = None
    source_url: str | None = None
    license: str | None = None
    references: list[CitationOut] = []


class DailyGoalOut(BaseModel):
    exam_id: int
    goal_name: str
    exam_date: date
    days_left: int
    practice: DailyPracticeOut | None = None


class DailyPracticeListOut(BaseModel):
    date: date
    goals: list[DailyGoalOut] = []


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsOut(BaseModel):
    email: EmailStr
    timezone: str
    created_at: datetime
    reminder_enabled: bool
    reminder_time: str
    llm_configured: bool


class SettingsUpdate(BaseModel):
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    reminder_enabled: bool | None = None
    reminder_time: str | None = None

    @field_validator("reminder_time")
    @classmethod
    def _valid_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parts = value.split(":")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise ValueError("提醒时间格式应为 HH:MM")
        hour, minute = int(parts[0]), int(parts[1])
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError("提醒时间格式应为 HH:MM")
        return f"{hour:02d}:{minute:02d}"

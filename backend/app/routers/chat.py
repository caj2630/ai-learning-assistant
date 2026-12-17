"""AI chat routes: conversations, per-conversation history, send (blocking and streaming)."""

import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import ColumnElement, delete, exists, func, select, update
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import get_current_user
from ..limiter import CHAT_LIMIT, DEFAULT_LIMIT, limiter
from ..models import (
    CONVERSATION_TITLE_DEFAULT,
    CONVERSATION_TITLE_MAX,
    ChatConversation,
    ChatMessage,
    User,
    utcnow,
)
from ..schemas import ChatConversationOut, ChatMessageOut, ChatReplyOut, ChatSendIn
from ..services.chat import build_context, fallback_reply
from ..services.knowledge import build_reference_block, search
from ..services.llm import LLMClient, LLMError, TokenUsage, get_llm_client
from ..services.stats import local_today

router = APIRouter(tags=["chat"])
settings = get_settings()
logger = logging.getLogger("app.chat")

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    # Tells nginx (and friends) not to buffer the stream into one response.
    "X-Accel-Buffering": "no",
}


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


def _get_owned_conversation(
    db: OrmSession, user: User, conversation_id: int
) -> ChatConversation:
    """The conversation, or 404 — which also covers "belongs to someone else".

    A 403 would confirm that the id exists; 404 leaks nothing.
    """
    conversation = db.scalar(
        select(ChatConversation).where(
            ChatConversation.id == conversation_id,
            ChatConversation.user_id == user.id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return conversation


def _usage_columns(usage: TokenUsage | None) -> dict:
    """Token columns for a reply; unknown usage stays NULL rather than 0."""
    if usage is None:
        return {}
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
    }


def _title_from(content: str) -> str:
    """First slice of the message, fit for a list entry.

    Control characters (newlines included) become spaces so a multi-line
    question does not turn into one run-on word.
    """
    cleaned = "".join(char if char.isprintable() else " " for char in content)
    cleaned = " ".join(cleaned.split())
    return cleaned[:CONVERSATION_TITLE_MAX] or CONVERSATION_TITLE_DEFAULT


def _has_message() -> ColumnElement[bool]:
    """Correlated test: does this conversation hold at least one message?"""
    return exists().where(ChatMessage.conversation_id == ChatConversation.id)


def _latest_empty_conversation(db: OrmSession, user_id: int) -> ChatConversation | None:
    """The most recently active conversation of this user that holds no messages.

    Emptiness is decided by the absence of messages, never by the title: a
    title stays at its default when the first message normalises to nothing,
    and treating such a conversation as empty would either splice a new topic
    onto its context or delete its real messages during cleanup.
    """
    return db.scalar(
        select(ChatConversation)
        .where(ChatConversation.user_id == user_id, ~_has_message())
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
        .limit(1)
    )


def _drop_other_empty_conversations(db: OrmSession, user_id: int, keep_id: int) -> int:
    """Delete this user's other conversations that hold no messages.

    One statement on purpose: the emptiness test and the delete are evaluated
    together, so a message committed by a concurrent request in between cannot
    be lost. Fetching the ids first and deleting them afterwards leaves exactly
    that window open — and a separate ``DELETE FROM chat_messages`` would then
    remove a message that was real all along.
    """
    result = db.execute(
        delete(ChatConversation).where(
            ChatConversation.user_id == user_id,
            ChatConversation.id != keep_id,
            ~_has_message(),
        )
    )
    return result.rowcount or 0


def _touch_conversation(
    db: OrmSession, conversation: ChatConversation, first_message: str
) -> None:
    """Bump ``updated_at``; name the conversation while it is still unnamed.

    The default title doubles as the "not named yet" marker, so no extra column
    is needed to tell a generated title from the placeholder.
    """
    values: dict = {"updated_at": utcnow()}
    if conversation.title == CONVERSATION_TITLE_DEFAULT:
        values["title"] = _title_from(first_message)
    db.execute(
        update(ChatConversation)
        .where(ChatConversation.id == conversation.id)
        .values(**values)
    )


def _trim_conversations(db: OrmSession, user_id: int) -> int:
    """Drop the least recently active conversations beyond the per-user cap."""
    keep_ids = db.scalars(
        select(ChatConversation.id)
        .where(ChatConversation.user_id == user_id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
        .limit(settings.chat_conversation_cap)
    ).all()
    if len(keep_ids) < settings.chat_conversation_cap:
        return 0

    stale_ids = db.scalars(
        select(ChatConversation.id).where(
            ChatConversation.user_id == user_id,
            ChatConversation.id.notin_(keep_ids),
        )
    ).all()
    if not stale_ids:
        return 0

    # Explicit, because upgraded databases carry ``conversation_id`` without a
    # foreign key and would not cascade.
    db.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(stale_ids)))
    db.execute(delete(ChatConversation).where(ChatConversation.id.in_(stale_ids)))
    logger.info(
        "会话数超过上限 %s，裁掉 %d 个最久未活跃的会话",
        settings.chat_conversation_cap,
        len(stale_ids),
    )
    return len(stale_ids)


@router.get("/chat/conversations", response_model=list[ChatConversationOut])
def list_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> list[ChatConversationOut]:
    conversations = db.scalars(
        select(ChatConversation)
        .where(ChatConversation.user_id == user.id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
        .limit(limit)
    ).all()
    if not conversations:
        return []

    counts = dict(
        db.execute(
            select(ChatMessage.conversation_id, func.count(ChatMessage.id))
            .where(ChatMessage.conversation_id.in_([c.id for c in conversations]))
            .group_by(ChatMessage.conversation_id)
        ).all()
    )
    return [
        ChatConversationOut(
            id=conversation.id,
            title=conversation.title,
            message_count=counts.get(conversation.id, 0),
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
        for conversation in conversations
    ]


@router.post(
    "/chat/conversations",
    response_model=ChatConversationOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(CHAT_LIMIT)
def create_conversation(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ChatConversationOut:
    """Create an empty conversation — or hand back the one that already exists.

    Idempotent: a user keeps at most one conversation without messages, so
    "new chat" never piles up identical entries. Reusing returns 200, creating
    returns 201.
    """
    reusable = _latest_empty_conversation(db, user.id)
    if reusable is not None:
        # Nothing was created, so the status code must not claim otherwise.
        response.status_code = status.HTTP_200_OK
        removed = _drop_other_empty_conversations(db, user.id, reusable.id)
        db.commit()
        if removed:
            logger.info(
                "复用空会话 %s，顺带清理其余 %d 个空会话", reusable.id, removed
            )
        return ChatConversationOut(
            id=reusable.id,
            title=reusable.title,
            message_count=0,
            created_at=reusable.created_at,
            updated_at=reusable.updated_at,
        )

    now = utcnow()
    conversation = ChatConversation(
        user_id=user.id,
        title=CONVERSATION_TITLE_DEFAULT,
        created_at=now,
        updated_at=now,
    )
    db.add(conversation)
    db.flush()
    # Only a genuinely new conversation can push the user past the cap; reuse
    # leaves the count unchanged and must never cost an existing conversation.
    _trim_conversations(db, user.id)
    db.commit()
    db.refresh(conversation)
    return ChatConversationOut(
        id=conversation.id,
        title=conversation.title,
        message_count=0,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.delete(
    "/chat/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT
)
@limiter.limit(DEFAULT_LIMIT)
def delete_conversation(
    request: Request,
    conversation_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    conversation = _get_owned_conversation(db, user, conversation_id)
    # Messages first, in the same transaction: an upgraded database has no
    # foreign key on ``conversation_id``, so the database will not cascade.
    db.execute(
        delete(ChatMessage).where(
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.user_id == user.id,
        )
    )
    db.delete(conversation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------


def _history_for_model(db: OrmSession, user_id: int, conversation_id: int) -> list[dict]:
    """Most recent messages of this conversation, in chronological order."""
    rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.user_id == user_id,
            ChatMessage.conversation_id == conversation_id,
        )
        .order_by(ChatMessage.id.desc())
        .limit(settings.chat_history_limit)
    ).all()
    return [{"role": row.role, "content": row.content} for row in reversed(rows)]


def _trim_storage(db: OrmSession, conversation_id: int) -> None:
    """Keep at most ``chat_message_cap`` messages in this conversation."""
    keep_ids = db.scalars(
        select(ChatMessage.id)
        .where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.id.desc())
        .limit(settings.chat_message_cap)
    ).all()
    if len(keep_ids) < settings.chat_message_cap:
        return
    db.execute(
        delete(ChatMessage).where(
            ChatMessage.conversation_id == conversation_id,
            ChatMessage.id.notin_(keep_ids),
        )
    )


def _retrieve_references(
    db: OrmSession, user: User, content: str, use_knowledge: bool
) -> tuple[str, list[dict]]:
    """Look up knowledge-base snippets for this message.

    A retrieval failure must never break the reply, so it degrades to "no
    hits" and is only logged.
    """
    if not use_knowledge:
        return "", []
    try:
        hits = search(db, user, content, settings.kb_search_top_k)
        return build_reference_block(db, hits)
    except Exception:
        logger.warning("知识库检索失败，按无命中处理", exc_info=True)
        return "", []


@router.get("/chat/messages", response_model=list[ChatMessageOut])
def list_messages(
    conversation_id: int = Query(ge=1),
    limit: int = Query(default=100, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> list[ChatMessage]:
    _get_owned_conversation(db, user, conversation_id)
    rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.user_id == user.id,
            ChatMessage.conversation_id == conversation_id,
        )
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


@router.post(
    "/chat/messages", response_model=ChatReplyOut, status_code=status.HTTP_201_CREATED
)
@limiter.limit(CHAT_LIMIT)
def send_message(
    request: Request,
    payload: ChatSendIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> ChatReplyOut:
    conversation = _get_owned_conversation(db, user, payload.conversation_id)
    user_message = ChatMessage(
        user_id=user.id,
        conversation_id=conversation.id,
        role="user",
        content=payload.content,
    )
    db.add(user_message)
    db.flush()
    _touch_conversation(db, conversation, payload.content)

    context = build_context(db, user, local_today(user.timezone))
    references, citations = _retrieve_references(
        db, user, payload.content, payload.use_knowledge
    )
    try:
        reply = llm.chat(
            _history_for_model(db, user.id, conversation.id),
            context,
            references=references,
        )
        generated_by = "llm"
        usage = llm.last_usage
    except LLMError:
        reply = fallback_reply(context)
        generated_by = "rules"
        usage = None
        # A rule-based reply never used the snippets, so it cites nothing.
        citations = []

    assistant_message = ChatMessage(
        user_id=user.id,
        conversation_id=conversation.id,
        role="assistant",
        content=reply,
        generated_by=generated_by,
        citations=citations,
        **_usage_columns(usage),
    )
    db.add(assistant_message)
    db.flush()
    _trim_storage(db, conversation.id)
    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)
    return ChatReplyOut(
        user_message=ChatMessageOut.model_validate(user_message),
        assistant_message=ChatMessageOut.model_validate(assistant_message),
    )


@router.post(
    "/chat/messages/stream", response_model=None, status_code=status.HTTP_200_OK
)
@limiter.limit(CHAT_LIMIT)
def stream_message(
    request: Request,
    payload: ChatSendIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> StreamingResponse:
    """Same contract as ``send_message``, but pushes the reply as it is produced.

    Events: ``meta`` (saved user message) → ``delta``* (incremental text) →
    ``done`` (saved assistant message). Errors after the stream starts are sent
    as ``error`` because the status code can no longer change.
    """
    conversation = _get_owned_conversation(db, user, payload.conversation_id)
    user_message = ChatMessage(
        user_id=user.id,
        conversation_id=conversation.id,
        role="user",
        content=payload.content,
    )
    db.add(user_message)
    db.flush()
    _touch_conversation(db, conversation, payload.content)

    context = build_context(db, user, local_today(user.timezone))
    history = _history_for_model(db, user.id, conversation.id)
    references, citations = _retrieve_references(
        db, user, payload.content, payload.use_knowledge
    )
    db.commit()
    db.refresh(user_message)
    user_payload = ChatMessageOut.model_validate(user_message).model_dump(mode="json")

    return StreamingResponse(
        _reply_events(
            user.id,
            conversation.id,
            user_payload,
            history,
            context,
            llm,
            references=references,
            citations=citations,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


def _persist_assistant(
    user_id: int,
    conversation_id: int,
    content: str,
    generated_by: str,
    citations: list[dict] | None = None,
    usage: TokenUsage | None = None,
) -> dict:
    """Save the reply on its own session — the request session may be gone."""
    with SessionLocal() as session:
        message = ChatMessage(
            user_id=user_id,
            conversation_id=conversation_id,
            role="assistant",
            content=content,
            generated_by=generated_by,
            citations=list(citations or []),
            **_usage_columns(usage),
        )
        session.add(message)
        session.flush()
        _trim_storage(session, conversation_id)
        session.commit()
        session.refresh(message)
        return ChatMessageOut.model_validate(message).model_dump(mode="json")


def _reply_events(
    user_id: int,
    conversation_id: int,
    user_payload: dict,
    history: list[dict],
    context: dict,
    llm: LLMClient,
    references: str = "",
    citations: list[dict] | None = None,
) -> Iterator[str]:
    """SSE event stream for one reply.

    Closing this generator early — which is what happens when the client hangs
    up — still saves whatever was already produced.
    """
    buffer: list[str] = []
    used_citations = list(citations or [])
    generated_by = "llm"
    finished = False
    yield _sse("meta", {"user_message": user_payload})

    try:
        try:
            for chunk in llm.chat_stream(history, context, references=references):
                buffer.append(chunk)
                yield _sse("delta", {"text": chunk})
        except LLMError as exc:
            if buffer:
                # Mid-stream failure: keep what the model produced, never
                # splice a rule-based reply onto a half-finished answer.
                yield _sse("error", {"detail": f"生成中断：{exc}"})
                return
            generated_by = "rules"
            # A rule-based reply never used the snippets, so it cites nothing.
            used_citations = []
            buffer.append(fallback_reply(context))
            yield _sse("delta", {"text": buffer[0]})

        if not buffer:
            yield _sse("error", {"detail": "模型未返回内容"})
            return

        saved = _persist_assistant(
            user_id,
            conversation_id,
            "".join(buffer),
            generated_by,
            used_citations,
            # Only an LLM reply that ran to completion carries usage; a
            # rule-based fallback or a broken stream reports none.
            llm.last_usage if generated_by == "llm" else None,
        )
        finished = True
        yield _sse("done", {"assistant_message": saved})
    finally:
        # The client went away before ``done``: keep what was generated so far
        # instead of dropping it, and never write an empty assistant message.
        if not finished and buffer:
            _persist_assistant(
                user_id,
                conversation_id,
                "".join(buffer),
                generated_by,
                used_citations,
                llm.last_usage if generated_by == "llm" else None,
            )


@router.get("/chat/context")
def chat_context(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict:
    """What the assistant can see. Surfaced in the UI so answers stay explainable."""
    return build_context(db, user, local_today(user.timezone))

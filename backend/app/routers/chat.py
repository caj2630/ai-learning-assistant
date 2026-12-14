"""AI chat routes: history, send (blocking and streaming), clear."""

import json
import logging
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import get_current_user
from ..limiter import CHAT_LIMIT, limiter
from ..models import ChatMessage, User
from ..schemas import ChatMessageOut, ChatReplyOut, ChatSendIn
from ..services.chat import build_context, fallback_reply
from ..services.knowledge import build_reference_block, search
from ..services.llm import LLMClient, LLMError, get_llm_client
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


def _history_for_model(db: OrmSession, user_id: int) -> list[dict]:
    """Most recent messages in chronological order, capped for the prompt."""
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id.desc())
        .limit(settings.chat_history_limit)
    ).all()
    return [{"role": row.role, "content": row.content} for row in reversed(rows)]


def _trim_storage(db: OrmSession, user_id: int) -> None:
    """Keep at most ``chat_message_cap`` messages per user."""
    keep_ids = db.scalars(
        select(ChatMessage.id)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.id.desc())
        .limit(settings.chat_message_cap)
    ).all()
    if len(keep_ids) < settings.chat_message_cap:
        return
    db.execute(
        delete(ChatMessage).where(
            ChatMessage.user_id == user_id, ChatMessage.id.notin_(keep_ids)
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
    limit: int = Query(default=100, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> list[ChatMessage]:
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.user_id == user.id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(rows))


@router.post("/chat/messages", response_model=ChatReplyOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(CHAT_LIMIT)
def send_message(
    request: Request,
    payload: ChatSendIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> ChatReplyOut:
    user_message = ChatMessage(user_id=user.id, role="user", content=payload.content)
    db.add(user_message)
    db.flush()

    context = build_context(db, user, local_today(user.timezone))
    references, citations = _retrieve_references(
        db, user, payload.content, payload.use_knowledge
    )
    try:
        reply = llm.chat(
            _history_for_model(db, user.id), context, references=references
        )
        generated_by = "llm"
    except LLMError:
        reply = fallback_reply(context)
        generated_by = "rules"
        # A rule-based reply never used the snippets, so it cites nothing.
        citations = []

    assistant_message = ChatMessage(
        user_id=user.id,
        role="assistant",
        content=reply,
        generated_by=generated_by,
        citations=citations,
    )
    db.add(assistant_message)
    db.flush()
    _trim_storage(db, user.id)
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
    user_message = ChatMessage(user_id=user.id, role="user", content=payload.content)
    db.add(user_message)
    db.flush()

    context = build_context(db, user, local_today(user.timezone))
    history = _history_for_model(db, user.id)
    references, citations = _retrieve_references(
        db, user, payload.content, payload.use_knowledge
    )
    db.commit()
    db.refresh(user_message)
    user_payload = ChatMessageOut.model_validate(user_message).model_dump(mode="json")

    return StreamingResponse(
        _reply_events(
            user.id,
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
    content: str,
    generated_by: str,
    citations: list[dict] | None = None,
) -> dict:
    """Save the reply on its own session — the request session may be gone."""
    with SessionLocal() as session:
        message = ChatMessage(
            user_id=user_id,
            role="assistant",
            content=content,
            generated_by=generated_by,
            citations=list(citations or []),
        )
        session.add(message)
        session.flush()
        _trim_storage(session, user_id)
        session.commit()
        session.refresh(message)
        return ChatMessageOut.model_validate(message).model_dump(mode="json")


def _reply_events(
    user_id: int,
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
            user_id, "".join(buffer), generated_by, used_citations
        )
        finished = True
        yield _sse("done", {"assistant_message": saved})
    finally:
        # The client went away before ``done``: keep what was generated so far
        # instead of dropping it, and never write an empty assistant message.
        if not finished and buffer:
            _persist_assistant(
                user_id, "".join(buffer), generated_by, used_citations
            )


@router.delete("/chat/messages", status_code=status.HTTP_204_NO_CONTENT)
def clear_messages(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/chat/context")
def chat_context(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict:
    """What the assistant can see. Surfaced in the UI so answers stay explainable."""
    return build_context(db, user, local_today(user.timezone))

"""AI chat routes: history, send, clear."""

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..limiter import CHAT_LIMIT, limiter
from ..models import ChatMessage, User
from ..schemas import ChatMessageOut, ChatReplyOut, ChatSendIn
from ..services.chat import build_context, fallback_reply
from ..services.llm import LLMClient, LLMError, get_llm_client
from ..services.stats import local_today

router = APIRouter(tags=["chat"])
settings = get_settings()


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
    try:
        reply = llm.chat(_history_for_model(db, user.id), context)
        generated_by = "llm"
    except LLMError:
        reply = fallback_reply(context)
        generated_by = "rules"

    assistant_message = ChatMessage(
        user_id=user.id,
        role="assistant",
        content=reply,
        generated_by=generated_by,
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

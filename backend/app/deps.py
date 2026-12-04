"""Shared FastAPI dependencies."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from .config import get_settings
from .db import get_db
from .models import Session, User, utcnow
from .security import hash_token


def get_current_session(
    request: Request, db: OrmSession = Depends(get_db)
) -> Session:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未认证")

    session = db.scalar(
        select(Session).where(Session.token_hash == hash_token(token))
    )
    if session is None or session.revoked_at is not None or session.expires_at <= utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="会话无效或已过期")
    return session


def get_current_user(
    session: Session = Depends(get_current_session),
    db: OrmSession = Depends(get_db),
) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    return user

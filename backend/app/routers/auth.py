"""Authentication routes."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_session, get_current_user
from ..emailer import EmailSender, get_email_sender
from ..limiter import AUTH_LIMIT, limiter
from ..models import PasswordResetToken, Session, User, utcnow
from ..schemas import (
    DeleteAccountIn,
    LoginIn,
    PasswordChangeIn,
    PasswordForgotIn,
    PasswordResetIn,
    RegisterIn,
    UserOut,
)
from ..security import generate_token, hash_password, hash_token, verify_password
from ..services.knowledge import unindex_user_documents

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_days * 24 * 3600,
        path="/",
    )


def _create_session(db: OrmSession, user: User) -> str:
    token = generate_token()
    expires_at = utcnow() + timedelta(days=settings.session_ttl_days)
    db.add(
        Session(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=expires_at,
        )
    )
    db.commit()
    return token


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(AUTH_LIMIT)
def register(
    request: Request,
    payload: RegisterIn,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> User:
    email = payload.email.lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该邮箱已被使用")

    user = User(email=email, password_hash=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)

    token = _create_session(db, user)
    _set_session_cookie(response, token)
    return user


@router.post("/login", response_model=UserOut)
@limiter.limit(AUTH_LIMIT)
def login(
    request: Request,
    payload: LoginIn,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> User:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not verify_password(user.password_hash, payload.password):
        # Same message for both cases to avoid account enumeration.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码错误"
        )

    token = _create_session(db, user)
    _set_session_cookie(response, token)
    return user


@router.post("/logout")
def logout(
    response: Response,
    session: Session = Depends(get_current_session),
    db: OrmSession = Depends(get_db),
) -> dict[str, str]:
    session.revoked_at = utcnow()
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"detail": "已登出"}


@router.post("/password/forgot")
@limiter.limit(AUTH_LIMIT)
def forgot_password(
    request: Request,
    payload: PasswordForgotIn,
    db: OrmSession = Depends(get_db),
    emailer: EmailSender = Depends(get_email_sender),
) -> dict[str, str]:
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is not None:
        token = generate_token()
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=utcnow()
                + timedelta(minutes=settings.password_reset_ttl_minutes),
            )
        )
        db.commit()
        link = f"{settings.frontend_base_url}/reset-password?token={token}"
        emailer.send(user.email, "重置密码", f"请点击链接重置密码：{link}")
    return {"detail": "如果该邮箱已注册，将收到重置邮件"}


@router.post("/password/reset")
def reset_password(
    payload: PasswordResetIn,
    db: OrmSession = Depends(get_db),
) -> dict[str, str]:
    token_row = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == hash_token(payload.token)
        )
    )
    if (
        token_row is None
        or token_row.used_at is not None
        or token_row.expires_at <= utcnow()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="重置链接无效或已过期"
        )

    user = db.get(User, token_row.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="用户不存在")

    user.password_hash = hash_password(payload.new_password)
    token_row.used_at = utcnow()
    db.execute(
        update(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()
    return {"detail": "密码已重置，请重新登录"}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.post("/password/change")
@limiter.limit(AUTH_LIMIT)
def change_password(
    request: Request,
    payload: PasswordChangeIn,
    session: Session = Depends(get_current_session),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确"
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="新密码不能与当前密码相同"
        )

    user.password_hash = hash_password(payload.new_password)
    # Keep the caller signed in; every other device has to log in again.
    db.execute(
        update(Session)
        .where(
            Session.user_id == user.id,
            Session.id != session.id,
            Session.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    db.commit()
    return {"detail": "密码已修改，其他设备已退出登录"}


@router.post("/logout-all")
def logout_all(
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict[str, str]:
    db.execute(
        update(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"detail": "已退出所有设备"}


@router.delete("/me")
@limiter.limit(AUTH_LIMIT)
def delete_account(
    request: Request,
    payload: DeleteAccountIn,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(user.password_hash, payload.password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="密码不正确"
        )
    # ON DELETE CASCADE removes sessions, exams, plans, logs, chat and settings.
    # The FTS5 index has no foreign key, so its rows are dropped explicitly first.
    unindex_user_documents(db, user.id)
    db.delete(user)
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"detail": "账号已删除"}

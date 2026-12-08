"""Account settings: timezone and daily study reminder preferences."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..models import User, UserSettings
from ..schemas import SettingsOut, SettingsUpdate

router = APIRouter(tags=["settings"])
settings = get_settings()


def get_or_create_settings(db: OrmSession, user: User) -> UserSettings:
    row = db.get(UserSettings, user.id)
    if row is None:
        row = UserSettings(user_id=user.id)
        db.add(row)
        db.flush()
    return row


def _to_out(user: User, row: UserSettings) -> SettingsOut:
    return SettingsOut(
        email=user.email,
        timezone=user.timezone,
        created_at=user.created_at,
        reminder_enabled=row.reminder_enabled,
        reminder_time=row.reminder_time,
        llm_configured=bool(settings.llm_api_key),
    )


@router.get("/settings", response_model=SettingsOut)
def read_settings(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> SettingsOut:
    return _to_out(user, get_or_create_settings(db, user))


@router.put("/settings", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> SettingsOut:
    row = get_or_create_settings(db, user)

    if payload.timezone is not None:
        try:
            ZoneInfo(payload.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="无效的时区"
            ) from exc
        user.timezone = payload.timezone

    if payload.reminder_enabled is not None:
        row.reminder_enabled = payload.reminder_enabled
    if payload.reminder_time is not None:
        row.reminder_time = payload.reminder_time

    db.commit()
    db.refresh(user)
    db.refresh(row)
    return _to_out(user, row)

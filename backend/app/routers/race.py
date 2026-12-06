"""Race tab: track flag (P10.2), call to grid (P10.3), leaderboard (P10.4).

Everyone reads; organizers and admins change things. Every change is published over the
WebSocket so open apps update live; pushes only where the plan says so.
"""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models import FLAGS, POSTING_ROLES, TrackFlag, User
from app.push import send_push
from app.realtime import manager, publish

router = APIRouter(prefix="/race", tags=["race"])
organizer = require_role(*POSTING_ROLES)


def name_of(user: User | None) -> str | None:
    return (user.display_name or user.username) if user else None


def everyone(db: Session) -> list[int]:
    return list(db.scalars(select(User.id).where(User.is_banned.is_(False))))


# ---------- Track flag ----------

FLAG_TEXT = {
    "GREEN": "🟢 GREEN FLAG · Track is running",
    "YELLOW": "🟡 YELLOW FLAG · Caution",
    "RED": "🔴 RED FLAG · Session stopped",
    "CHEQUERED": "🏁 CHEQUERED FLAG · Session over",
}


class FlagIn(BaseModel):
    flag: str = Field(pattern=f"^({'|'.join(FLAGS)})$")
    message: str | None = Field(default=None, max_length=140)

    @field_validator("message")
    @classmethod
    def blank_to_none(cls, v: str | None) -> str | None:
        return " ".join(v.split()) or None if v else None


class FlagOut(BaseModel):
    flag: str
    message: str | None
    set_by_name: str | None
    created_at: datetime | None


def _flag_out(db: Session, row: TrackFlag | None) -> FlagOut:
    if row is None:
        return FlagOut(flag="GREEN", message=None, set_by_name=None, created_at=None)
    return FlagOut(
        flag=row.flag,
        message=row.message,
        set_by_name=name_of(db.get(User, row.set_by)) if row.set_by else None,
        created_at=row.created_at,
    )


@router.get("/flag", response_model=FlagOut)
def current_flag(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(TrackFlag).order_by(TrackFlag.id.desc()).limit(1))
    return _flag_out(db, row)


@router.get("/flag/history", response_model=list[FlagOut])
def flag_history(_: User = Depends(organizer), db: Session = Depends(get_db)):
    rows = db.scalars(select(TrackFlag).order_by(TrackFlag.id.desc()).limit(50)).all()
    return [_flag_out(db, r) for r in rows]


@router.post("/flag", response_model=FlagOut, status_code=201)
def set_flag(body: FlagIn, me: User = Depends(organizer), db: Session = Depends(get_db)):
    """Change the track status: live banner for everyone + a push to everyone."""
    row = TrackFlag(flag=body.flag, message=body.message, set_by=me.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    out = _flag_out(db, row)
    publish(manager.online_user_ids(), {"type": "flag", "flag": out.model_dump(mode="json")})
    send_push(
        everyone(db),
        {"title": FLAG_TEXT[row.flag], "body": row.message or "", "url": "/race", "tag": "track-flag"},
    )
    return out

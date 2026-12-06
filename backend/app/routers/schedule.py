"""Schedule: everyone reads (filtered by audience), admins add / edit / delete.

Audience: "all" = everyone; "COCKPIT" / "AUTONOMA" = participants of that tier;
"organizers" = organizers + admins. Organizers and admins see every event.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models import AUDIENCES, Event, Team, User
from app.realtime import manager, publish

router = APIRouter(prefix="/schedule", tags=["schedule"])


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    starts_at: datetime
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=100)
    audience: str = Field(default="all", pattern=f"^({'|'.join(AUDIENCES)})$")

    @model_validator(mode="after")
    def check(self):
        self.title = self.title.strip()
        self.location = (self.location or "").strip() or None
        if not self.title:
            raise ValueError("Title can't be empty")
        if self.starts_at.tzinfo is None:
            raise ValueError("Times need a timezone (send ISO 8601 with an offset)")
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise ValueError("The end must be after the start")
        return self


class EventOut(BaseModel):
    id: int
    title: str
    starts_at: datetime
    ends_at: datetime | None
    location: str | None
    audience: str
    from_paddock: bool = False  # Academy / race-day times mirrored from JAGP Paddock: read-only here

    model_config = ConfigDict(from_attributes=True)


def audiences_for(db: Session, user: User) -> tuple[str, ...]:
    if user.role in ("organizer", "admin"):
        return AUDIENCES
    tier = db.scalar(select(Team.tier).where(Team.id == user.team_id)) if user.team_id else None
    return ("all", tier) if tier else ("all",)


def _changed() -> None:
    """Tell open apps to re-fetch the schedule."""
    publish(manager.online_user_ids(), {"type": "schedule.changed"})


@router.get("", response_model=list[EventOut])
def list_events(me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    events = db.scalars(
        select(Event).where(Event.audience.in_(audiences_for(db, me))).order_by(Event.starts_at, Event.id)
    ).all()
    return [_out(e) for e in events]


def _out(e: Event) -> EventOut:
    out = EventOut.model_validate(e)
    out.from_paddock = e.paddock_key is not None
    return out


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    body: EventIn, _: User = Depends(require_role("admin")), db: Session = Depends(get_db)
):
    event = Event(**body.model_dump())
    db.add(event)
    db.commit()
    _changed()
    return event


def _get(db: Session, event_id: int) -> Event:
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    if event.paddock_key is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Managed in JAGP Paddock: change it there (paddock.jagp.live)")
    return event


@router.put("/{event_id}", response_model=EventOut)
def update_event(
    event_id: int,
    body: EventIn,
    _: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    event = _get(db, event_id)
    if body.starts_at != event.starts_at:
        event.reminder_sent = False  # moved: remind again before the new time
    for k, v in body.model_dump().items():
        setattr(event, k, v)
    db.commit()
    _changed()
    return event


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: int, _: User = Depends(require_role("admin")), db: Session = Depends(get_db)
):
    db.delete(_get(db, event_id))
    db.commit()
    _changed()


def audience_user_ids(db: Session, audience: str) -> list[int]:
    """Who gets the reminder for an event (not banned)."""
    q = select(User.id).where(User.is_banned.is_(False))
    if audience == "organizers":
        q = q.where(User.role.in_(("organizer", "admin")))
    elif audience != "all":  # a tier: that tier's participants
        q = q.join(Team, Team.id == User.team_id).where(Team.tier == audience)
    return list(db.scalars(q))


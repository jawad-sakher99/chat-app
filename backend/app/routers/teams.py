"""Team pages (P10.8): members, tier, photos, description and published results.

Everyone can read a team page. The description and photos can be changed by the team's
own members and by admins.
"""
import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import storage
from app.database import get_db
from app.deps import get_current_user
from app.images import InvalidImage, make_chat_image
from app.models import Chat, RaceSession, SessionEntry, Team, User
from app.routers.race import session_results
from app.routers.chats import MAX_IMAGE_BYTES
from app.schemas import PublicUserOut

router = APIRouter(prefix="/teams", tags=["teams"])
log = logging.getLogger(__name__)
PHOTOS = {"team": "photo_key", "car": "car_photo_key"}


class MemberOut(PublicUserOut):
    role: str


class TeamResult(BaseModel):
    session_id: int
    session_name: str
    rank: int | None
    best_ms: int | None
    result_status: str | None
    teams_in_session: int
    published_at: datetime


class TeamPage(BaseModel):
    id: int
    name: str
    number: int
    tier: str
    description: str | None
    photo_url: str | None
    car_photo_url: str | None
    chat_id: int | None  # the team group (only useful to its members)
    can_edit: bool
    members: list[MemberOut]
    results: list[TeamResult]


class TeamEdit(BaseModel):
    description: str | None = Field(default=None, max_length=300)

    @field_validator("description")
    @classmethod
    def clean(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


def _team(db: Session, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
    return team


def _can_edit(me: User, team: Team) -> bool:
    return me.role == "admin" or me.team_id == team.id


def _editable(db: Session, team_id: int, me: User) -> Team:
    team = _team(db, team_id)
    if not _can_edit(me, team):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the team's members can change its page")
    return team


def _page(db: Session, team: Team, me: User) -> TeamPage:
    members = db.scalars(
        select(User).where(User.team_id == team.id, User.is_banned.is_(False)).order_by(User.created_at)
    ).all()
    results = []
    sessions = db.scalars(
        select(RaceSession).join(SessionEntry, SessionEntry.session_id == RaceSession.id)
        .where(SessionEntry.team_id == team.id, RaceSession.published_at.is_not(None))
        .order_by(RaceSession.published_at)
    ).all()
    for s in sessions:  # a handful per team: computing each leaderboard is cheap
        rows = session_results(db, s)
        row = next(r for r in rows if r.team_id == team.id)
        results.append(TeamResult(
            session_id=s.id, session_name=s.name, rank=row.rank, best_ms=row.best_ms,
            result_status=row.result_status, teams_in_session=len(rows), published_at=s.published_at,
        ))
    chat_id = db.scalar(select(Chat.id).where(Chat.kind == "team", Chat.team_id == team.id))
    return TeamPage(
        id=team.id, name=team.name, number=team.number, tier=team.tier, description=team.description,
        photo_url=storage.presigned_url(team.photo_key) if team.photo_key else None,
        car_photo_url=storage.presigned_url(team.car_photo_key) if team.car_photo_key else None,
        chat_id=chat_id if me.team_id == team.id else None,
        can_edit=_can_edit(me, team),
        members=[MemberOut(**PublicUserOut.from_user(u).model_dump(), role=u.role) for u in members],
        results=results,
    )


@router.get("/{team_id}", response_model=TeamPage)
def get_team(team_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _page(db, _team(db, team_id), me)


@router.patch("/{team_id}", response_model=TeamPage)
def edit_team(team_id: int, body: TeamEdit, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    team = _editable(db, team_id, me)
    team.description = body.description
    db.commit()
    return _page(db, team, me)


def _delete_quietly(key: str | None) -> None:
    if key:
        try:
            storage.delete_object(key)
        except Exception:
            log.warning("Could not delete old team photo %s", key, exc_info=True)


@router.put("/{team_id}/photos/{kind}", response_model=TeamPage)
def upload_photo(
    team_id: int, kind: str, file: UploadFile = File(...),
    me: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """kind = team | car. Stored resized as WebP (metadata stripped), like chat photos."""
    if kind not in PHOTOS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown photo")
    team = _editable(db, team_id, me)
    data = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image must be 10 MB or smaller")
    try:
        image, _, _ = make_chat_image(data)
    except InvalidImage as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    key = f"teams/{team.id}/{kind}-{uuid.uuid4().hex}.webp"
    storage.upload_bytes(key, image, "image/webp")
    old = getattr(team, PHOTOS[kind])
    setattr(team, PHOTOS[kind], key)
    db.commit()
    _delete_quietly(old)
    return _page(db, team, me)


@router.delete("/{team_id}/photos/{kind}", response_model=TeamPage)
def remove_photo(team_id: int, kind: str, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if kind not in PHOTOS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown photo")
    team = _editable(db, team_id, me)
    old = getattr(team, PHOTOS[kind])
    setattr(team, PHOTOS[kind], None)
    db.commit()
    _delete_quietly(old)
    return _page(db, team, me)

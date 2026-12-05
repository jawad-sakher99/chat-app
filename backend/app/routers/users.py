import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app import storage
from app.database import get_db
from app.deps import get_current_user
from app.images import InvalidImage, make_avatar
from app.models import Team, User
from app.schemas import ProfileUpdate, SearchUserOut, UserOut

router = APIRouter(prefix="/users", tags=["users"])
log = logging.getLogger(__name__)

MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB upload limit


@router.get("/me", response_model=UserOut)
def get_my_profile(user: User = Depends(get_current_user)):
    return UserOut.from_user(user)


def _escape_like(text: str) -> str:
    # "_" and "%" are wildcards in LIKE, and "_" is allowed in usernames.
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/search", response_model=list[SearchUserOut])
def search_users(
    q: str = Query(min_length=1, max_length=60),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Find people by username, display name or team name (case-insensitive).

    Ranking: exact match, then starts-with, then contains. "Contains" is an ILIKE that the
    trigram GIN indexes (migration 0018) answer without scanning the table.
    """
    term = q.strip().lstrip("@").lower()
    if not term:
        return []
    esc = _escape_like(term)
    fields = (User.username, User.display_name, Team.name)

    def any_field(pattern):
        return or_(*(f.ilike(pattern, escape="\\") for f in fields))

    rank = case(
        (or_(*(func.lower(f) == term for f in fields)), 0),
        (any_field(f"{esc}%"), 1),
        else_=2,
    )
    rows = db.execute(
        select(User, Team.name)
        .outerjoin(Team, Team.id == User.team_id)
        .where(any_field(f"%{esc}%"), User.id != user.id)
        .order_by(rank, User.username)
        .limit(20)
    ).all()
    return [SearchUserOut.from_user(u, team_name) for u, team_name in rows]


@router.patch("/me", response_model=UserOut)
def update_my_profile(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # exclude_unset: a field left out of the request stays as it is.
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    return UserOut.from_user(user)


def _delete_quietly(key: str | None) -> None:
    """Remove an old file; a failure here shouldn't fail the request."""
    if not key:
        return
    try:
        storage.delete_object(key)
    except Exception:
        log.warning("Could not delete old avatar %s", key, exc_info=True)


@router.put("/me/avatar", response_model=UserOut)
def upload_avatar(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = file.file.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image must be 5 MB or smaller")
    try:
        avatar = make_avatar(data)
    except InvalidImage as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))

    # A new random key per upload: old links stop working and caches never show a stale image.
    new_key = f"avatars/{user.id}/{uuid.uuid4().hex}.webp"
    storage.upload_bytes(new_key, avatar, "image/webp")

    old_key, user.avatar_key = user.avatar_key, new_key
    db.commit()
    _delete_quietly(old_key)
    return UserOut.from_user(user)


@router.delete("/me/avatar", response_model=UserOut)
def remove_avatar(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    old_key, user.avatar_key = user.avatar_key, None
    db.commit()
    _delete_quietly(old_key)
    return UserOut.from_user(user)

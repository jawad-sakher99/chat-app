import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app import storage
from app.database import get_db
from app.deps import get_current_user
from app.images import InvalidImage, make_avatar
from app.models import User
from app.schemas import ProfileUpdate, PublicUserOut, UserOut

router = APIRouter(prefix="/users", tags=["users"])
log = logging.getLogger(__name__)

MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB upload limit


@router.get("/me", response_model=UserOut)
def get_my_profile(user: User = Depends(get_current_user)):
    return UserOut.from_user(user)


def _escape_like(text: str) -> str:
    # "_" and "%" are wildcards in LIKE, and "_" is allowed in usernames.
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/search", response_model=list[PublicUserOut])
def search_users(
    q: str = Query(min_length=1, max_length=30),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Find other users whose username contains `q`. Exact and prefix matches come first."""
    term = q.strip().lstrip("@").lower()
    if not term:
        return []
    pattern = f"%{_escape_like(term)}%"
    rank = case(
        (User.username == term, 0),
        (User.username.startswith(term, autoescape=True), 1),
        else_=2,
    )
    results = db.scalars(
        select(User)
        .where(User.username.like(pattern, escape="\\"), User.id != user.id)
        .order_by(rank, User.username)
        .limit(20)
    )
    return [PublicUserOut.from_user(u) for u in results]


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

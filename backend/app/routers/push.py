from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models import PushSubscription, User
from app.push import push_enabled

router = APIRouter(prefix="/push", tags=["push"])


def check_endpoint(url: str) -> str:
    """Only real push services: the server will POST to this URL, so an arbitrary URL
    would let anyone make our server call internal addresses (SSRF)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    allowed = any(host == h or host.endswith("." + h) for h in settings.push_allowed_hosts)
    local = host in ("127.0.0.1", "localhost")  # only if explicitly allowed (tests)
    if not allowed or (parts.scheme != "https" and not local):
        raise ValueError("Unsupported push service")
    return url


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscribe(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: PushKeys

    _endpoint = field_validator("endpoint")(check_endpoint)


class PushUnsubscribe(BaseModel):
    endpoint: str = Field(max_length=2000)


@router.get("/public-key")
def public_key():
    """The VAPID public key the browser needs to subscribe."""
    if not push_enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Push notifications are not configured")
    return {"public_key": settings.vapid_public_key}


@router.post("/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(
    body: PushSubscribe, me: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Save (or move to me) this device's subscription."""
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=body.endpoint, user_id=me.id)
        db.add(sub)
    sub.user_id = me.id  # same device, now logged in as someone else
    sub.p256dh = body.keys.p256dh
    sub.auth = body.keys.auth
    db.commit()


@router.post("/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(
    body: PushUnsubscribe, me: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == me.id
        )
    )
    db.commit()

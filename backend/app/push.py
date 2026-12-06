"""Web Push notifications (VAPID).

Each browser that opts in gives us a subscription: a push-service URL (Google, Mozilla,
Apple…) plus keys. pywebpush encrypts the payload so only that browser can read it, and
signs the request with our VAPID private key so the push service knows it's us.

Sending happens on a small background thread pool, so a slow push service never delays
the HTTP response that created the message.
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from pywebpush import WebPushException, webpush
from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal
from app.models import PushSubscription

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")

TTL_SECONDS = 24 * 60 * 60  # push service keeps undelivered notifications for a day


def push_enabled() -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def _send_now(user_ids: list[int], payload: dict) -> int:
    """Send to every subscription of these users. Returns how many succeeded."""
    with SessionLocal() as db:
        subs = db.scalars(
            select(PushSubscription).where(PushSubscription.user_id.in_(user_ids))
        ).all()
        who = user_ids if len(user_ids) <= 10 else f"{len(user_ids)} users"
        log.info("Push to %s: %d subscription(s)", who, len(subs))
        sent, expired = 0, []
        for sub in subs:
            host = urlsplit(sub.endpoint).hostname  # log the push service, not the secret URL
            try:
                webpush(
                    subscription_info={
                        "endpoint": sub.endpoint,
                        "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                    },
                    data=json.dumps(payload),
                    vapid_private_key=settings.vapid_private_key,
                    vapid_claims={"sub": settings.vapid_subject},
                    ttl=TTL_SECONDS,
                    timeout=10,
                )
                sent += 1
            except WebPushException as e:
                resp = e.response
                status = resp.status_code if resp is not None else None
                body = resp.text[:300] if resp is not None else str(e)
                log.warning("Push failed: sub %s (%s) status %s: %s", sub.id, host, status, body)
                if status in (404, 410):  # unsubscribed / expired: forget this device
                    expired.append(sub.id)
            except Exception:
                log.warning("Push failed: sub %s (%s)", sub.id, host, exc_info=True)
        log.info("Push result: %d/%d sent, %d expired removed", sent, len(subs), len(expired))
        if expired:
            db.execute(delete(PushSubscription).where(PushSubscription.id.in_(expired)))
            db.commit()
        return sent


def send_push(user_ids: list[int], payload: dict) -> None:
    """Queue notifications for these users (returns immediately)."""
    if not push_enabled() or not user_ids:
        return
    _pool.submit(_send_now, list(user_ids), payload)

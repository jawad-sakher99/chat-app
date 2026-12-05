"""Tiny in-memory rate limiter (sliding window) for login, sign-up and OTP endpoints.

shortcut: counts live in this one process, like the WebSocket map in realtime.py.
With several servers, move the counts to Redis (or use slowapi with a Redis backend).
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.config import settings

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()  # sync endpoints run on several worker threads


def _recent(key: str, window: float) -> deque[float]:
    q = _hits[key]
    cutoff = time.monotonic() - window
    while q and q[0] <= cutoff:
        q.popleft()
    return q


def hit(key: str, limit: int, window: float) -> bool:
    """Record one attempt for `key`; False if it went over `limit` within `window` seconds."""
    with _lock:
        q = _recent(key, window)
        if len(q) >= limit:
            return False
        q.append(time.monotonic())
        return True


def undo(key: str) -> None:
    """Give back the newest attempt recorded for `key` (e.g. the login turned out correct)."""
    with _lock:
        q = _hits.get(key)
        if q:
            q.pop()


def client_ip(request: Request) -> str:
    """The real client IP. With CLIENT_IP_HEADER set (Railway: X-Real-IP) only that header
    counts: the host's edge proxy overwrites it, so a client can't fake it, unlike the
    left part of X-Forwarded-For. Per-email buckets still back this up."""
    if settings.client_ip_header:
        ip = request.headers.get(settings.client_ip_header, "").strip()
        if ip:
            return ip
    return request.client.host if request.client else "unknown"


def limit(request: Request, name: str, max_hits: int, window: float, who: str | None = None) -> None:
    """Raise 429 if this client IP (or `who`, e.g. an email) did `name` too often."""
    key = f"{name}:{who}" if who is not None else f"{name}:ip:{client_ip(request)}"
    if not hit(key, max_hits, window):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Wait a few minutes and try again.",
            headers={"Retry-After": str(int(window))},
        )

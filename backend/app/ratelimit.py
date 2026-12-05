"""Tiny in-memory rate limiter (sliding window) for login, sign-up and OTP endpoints.

shortcut: counts live in this one process, like the WebSocket map in realtime.py.
With several servers, move the counts to Redis (or use slowapi with a Redis backend).
"""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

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


def full(key: str, limit: int, window: float) -> bool:
    """True if `key` already used up its limit (checks without counting an attempt)."""
    with _lock:
        return len(_recent(key, window)) >= limit


def limit(request: Request, name: str, max_hits: int, window: float, who: str | None = None) -> None:
    """Raise 429 if this client IP (or `who`, e.g. an email) did `name` too often.

    shortcut: the IP comes from X-Forwarded-For, which the host's proxy setting trusts from
    anyone (--forwarded-allow-ips "*"), so a client can fake it. That's why every sensitive
    endpoint also has a per-email bucket. Upgrade: trust only the host's proxy IPs.
    """
    key = f"{name}:{who}" if who is not None else f"{name}:ip:{request.client.host}"
    if not hit(key, max_hits, window):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many attempts. Wait a few minutes and try again.",
            headers={"Retry-After": str(int(window))},
        )

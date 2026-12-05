"""Real-time delivery over WebSockets.

The server keeps every open socket per user in memory. HTTP endpoints save changes to
the database first, then call `publish()` to push an event to the people who should see it.
One user can have several sockets (phone + laptop), so we send to all of them.

Limitation (fine for one server): this map lives in one process. With several servers,
you'd add a pub/sub layer (e.g. Redis) so every server can reach every socket.
"""
import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterable

import anyio
from fastapi import WebSocket

log = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = defaultdict(set)
        # Sockets whose tab/app is in the background: still get live events, but don't
        # count as "online", so the user also gets a push.
        self._hidden: set[WebSocket] = set()

    def add(self, user_id: int, ws: WebSocket) -> None:
        self._sockets[user_id].add(ws)

    def remove(self, user_id: int, ws: WebSocket) -> None:
        self._hidden.discard(ws)
        sockets = self._sockets.get(user_id)
        if sockets:
            sockets.discard(ws)
            if not sockets:
                del self._sockets[user_id]

    def set_visible(self, ws: WebSocket, visible: bool) -> None:
        (self._hidden.discard if visible else self._hidden.add)(ws)

    def online_user_ids(self) -> list[int]:
        """Everyone with at least one open socket (visible or not)."""
        return list(self._sockets)

    def is_online(self, user_id: int) -> bool:
        """True if the user has at least one open socket whose app is on screen."""
        return any(ws not in self._hidden for ws in self._sockets.get(user_id, ()))

    async def send_to_users(self, user_ids: Iterable[int], event: dict) -> None:
        targets = [(uid, ws) for uid in set(user_ids) for ws in list(self._sockets.get(uid, ()))]
        if not targets:
            return
        results = await asyncio.gather(
            *(ws.send_json(event) for _, ws in targets), return_exceptions=True
        )
        for (uid, ws), result in zip(targets, results):
            if isinstance(result, Exception):  # socket died mid-send: forget it
                self.remove(uid, ws)


    async def disconnect(self, user_id: int, code: int) -> None:
        """Close all of a user's sockets (ban / delete). The client sees the close code."""
        for ws in list(self._sockets.get(user_id, ())):
            self.remove(user_id, ws)
            try:
                await ws.close(code=code)
            except Exception:
                pass  # already gone


manager = ConnectionManager()


def publish(user_ids: Iterable[int], event: dict) -> None:
    """Push an event from normal (sync) endpoint code.

    FastAPI runs `def` endpoints in a worker thread; `anyio.from_thread.run` hands the
    async send back to the event loop and waits for it. Delivery problems are logged,
    never raised: the change is already saved, and clients re-sync when they reconnect.
    """
    user_ids = list(user_ids)
    try:
        anyio.from_thread.run(manager.send_to_users, user_ids, event)
    except Exception:
        log.warning("Real-time publish failed for %s", event.get("type"), exc_info=True)


def kick(user_id: int, code: int = 4401) -> None:
    """Close a user's sockets from sync endpoint code (4401 = the client logs out)."""
    try:
        anyio.from_thread.run(manager.disconnect, user_id, code)
    except Exception:
        log.warning("Could not disconnect user %s", user_id, exc_info=True)

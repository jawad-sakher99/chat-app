import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.models import User
from app.realtime import manager
from app.security import decode_access_token

router = APIRouter()

AUTH_TIMEOUT_SECONDS = 10
CLOSE_UNAUTHORIZED = 4401  # custom close code: the client should log in again


def _load_user(user_id: int) -> User | None:
    with SessionLocal() as db:
        return db.get(User, user_id)


async def _authenticate(ws: WebSocket) -> User | None:
    """The first message must be {"type": "auth", "token": "<jwt>"}.

    (Not ?token= in the URL: URLs end up in server and proxy logs.)
    """
    try:
        raw = await asyncio.wait_for(ws.receive_text(), AUTH_TIMEOUT_SECONDS)
        msg = json.loads(raw)
    except (TimeoutError, ValueError, WebSocketDisconnect):
        return None
    if not isinstance(msg, dict) or msg.get("type") != "auth":
        return None
    user_id = decode_access_token(str(msg.get("token", "")))
    if user_id is None:
        return None
    return await run_in_threadpool(_load_user, user_id)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    user = await _authenticate(ws)
    if user is None:
        await ws.close(code=CLOSE_UNAUTHORIZED)
        return

    manager.add(user.id, ws)
    try:
        await ws.send_json({"type": "ready", "user_id": user.id})
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
            # Client → server events (typing, ...) are added in later features.
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        manager.remove(user.id, ws)

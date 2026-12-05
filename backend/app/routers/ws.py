import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.models import ChatMember, User
from app.realtime import manager
from app.deps import user_for_token

router = APIRouter()

AUTH_TIMEOUT_SECONDS = 10
CLOSE_UNAUTHORIZED = 4401  # custom close code: the client should log in again
# The client pings every 25 s. A suspended phone sends nothing (and no close), so without
# this it would stay "online" forever and never get a push. 2.5 pings = one may be lost.
IDLE_TIMEOUT_SECONDS = 62.5


def _load_user(token: str) -> User | None:
    with SessionLocal() as db:
        return user_for_token(db, token)


def _still_allowed(user_id: int, token_version: int) -> bool:
    with SessionLocal() as db:
        u = db.get(User, user_id)
        return u is not None and not u.is_banned and u.token_version == token_version


def _members_if_member(chat_id: int, user_id: int) -> list[int] | None:
    """All member ids of the chat, or None if user_id isn't one of them."""
    with SessionLocal() as db:
        members = list(db.scalars(select(ChatMember.user_id).where(ChatMember.chat_id == chat_id)))
    return members if user_id in members else None


async def _relay_typing(user: User, msg: dict) -> None:
    """Forward "I'm typing in chat X" to the other members. Never stored."""
    chat_id = msg.get("chat_id")
    if not isinstance(chat_id, int):
        return
    members = await run_in_threadpool(_members_if_member, chat_id, user.id)
    if members is None:  # not a member: ignore silently
        return
    others = [m for m in members if m != user.id]
    await manager.send_to_users(others, {"type": "typing", "chat_id": chat_id, "user_id": user.id})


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
    return await run_in_threadpool(_load_user, str(msg.get("token", "")))


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    user = await _authenticate(ws)
    if user is None:
        await ws.close(code=CLOSE_UNAUTHORIZED)
        return

    manager.add(user.id, ws)
    # Check again AFTER registering: a ban that landed between the first check and add()
    # found no socket to close (kick() ran too early), so close it here instead.
    if not await run_in_threadpool(_still_allowed, user.id, user.token_version):
        manager.remove(user.id, ws)
        await ws.close(code=CLOSE_UNAUTHORIZED)
        return
    try:
        await ws.send_json({"type": "ready", "user_id": user.id})
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), IDLE_TIMEOUT_SECONDS)
            except TimeoutError:
                await ws.close()  # client reconnects if it is actually alive
                break
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
            elif msg.get("type") == "visibility":
                manager.set_visible(ws, msg.get("visible") is not False)
            elif msg.get("type") == "typing":
                await _relay_typing(user, msg)
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass  # RuntimeError: close() on a socket that is already dead
    finally:
        manager.remove(user.id, ws)

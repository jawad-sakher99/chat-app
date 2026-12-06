"""Help Desk (P10.5): "Ask organizers".

Each team (or user without a team) has one support thread: a chat of kind "support" whose
members are the team + every organizer/admin, so messages, media, read receipts and push all
reuse the chat code. Participants only see their own thread (membership); organizers get an
inbox of all threads, unread first, with a Resolved toggle.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import channels
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models import POSTING_ROLES, Chat, ChatMember, Message, User
from app.realtime import publish
from app.routers.chats import chat_out, member_ids, name_of
from app.schemas import ChatOut, MessageOut

router = APIRouter(prefix="/support", tags=["support"])
organizer = require_role(*POSTING_ROLES)


@router.post("/mine", response_model=ChatOut)
def my_thread(me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """My team's Help Desk thread (created on first use)."""
    if me.role in POSTING_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Organizers answer in the Help Desk inbox")
    chat = channels.support_thread(db, me)
    db.commit()
    return chat_out(db, chat, me)


class InboxItem(BaseModel):
    chat_id: int
    name: str
    last_message: MessageOut | None
    last_sender_name: str | None
    unread_count: int
    resolved: bool
    resolved_by_name: str | None
    answered_by_name: str | None  # the organizer who wrote last in this thread


@router.get("/inbox", response_model=list[InboxItem])
def inbox(me: User = Depends(organizer), db: Session = Depends(get_db)):
    chats = db.scalars(select(Chat).where(Chat.kind == "support")).all()
    ids = [c.id for c in chats]
    if not ids:
        return []
    last = {m.chat_id: m for m in db.scalars(
        select(Message).where(Message.chat_id.in_(ids)).order_by(Message.chat_id, Message.id.desc())
        .distinct(Message.chat_id)
    )}
    # Last organizer reply per thread (DISTINCT ON chat_id, newest first).
    answered = {
        chat_id: display or username
        for chat_id, display, username in db.execute(
            select(Message.chat_id, User.display_name, User.username)
            .join(User, User.id == Message.sender_id)
            .where(Message.chat_id.in_(ids), User.role.in_(POSTING_ROLES), Message.kind != "system")
            .order_by(Message.chat_id, Message.id.desc())
            .distinct(Message.chat_id)
        )
    }
    # My unread messages per thread (same rule as the chat list).
    unread = dict(db.execute(
        select(Message.chat_id, func.count())
        .join(ChatMember, (ChatMember.chat_id == Message.chat_id) & (ChatMember.user_id == me.id))
        .where(
            Message.chat_id.in_(ids),
            Message.sender_id != me.id,
            Message.kind != "system",
            Message.id > func.coalesce(ChatMember.last_read_message_id, 0),
        )
        .group_by(Message.chat_id)
    ).all())
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(
        {m.sender_id for m in last.values()} | {c.resolved_by for c in chats if c.resolved_by}
    )))}
    items = [
        InboxItem(
            chat_id=c.id,
            name=c.name or "Help Desk",
            last_message=MessageOut.model_validate(last[c.id]) if c.id in last else None,
            last_sender_name=name_of(users[last[c.id].sender_id]) if c.id in last and last[c.id].sender_id in users else None,
            unread_count=unread.get(c.id, 0),
            resolved=c.resolved_at is not None,
            resolved_by_name=name_of(users[c.resolved_by]) if c.resolved_by in users else None,
            answered_by_name=answered.get(c.id),
        )
        for c in chats
    ]
    # Unread first, then open threads, then the most recent activity.
    items.sort(key=lambda i: (i.unread_count == 0, i.resolved, -(i.last_message.id if i.last_message else 0)))
    return items


class ResolvedIn(BaseModel):
    resolved: bool


@router.post("/{chat_id}/resolved", status_code=204)
def set_resolved(chat_id: int, body: ResolvedIn, me: User = Depends(organizer), db: Session = Depends(get_db)):
    chat = db.get(Chat, chat_id)
    if chat is None or chat.kind != "support":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Thread not found")
    chat.resolved_at = datetime.now(timezone.utc) if body.resolved else None
    chat.resolved_by = me.id if body.resolved else None
    db.commit()
    publish(member_ids(db, chat.id), {"type": "support.changed", "chat_id": chat.id})

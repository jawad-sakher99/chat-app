import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app import storage
from app.database import get_db
from app.audio import MAX_VOICE_BYTES, MAX_VOICE_MS, InvalidAudio, detect_audio
from app.deps import get_current_user, require_role
from app.images import InvalidImage, make_chat_image
from app import media
from app.models import POSTING_ROLES, Chat, ChatMember, Message, Poll, PollOption, PollVote, Reaction, User
from app.push import send_push
from app.realtime import manager, publish
from app.schemas import (
    ChatOut,
    DirectChatCreate,
    ForwardRequest,
    GroupCreate,
    GroupRename,
    MarkRead,
    MediaCreate,
    MembersAdd,
    MessageCreate,
    MessageEdit,
    MessageOut,
    PollCreate,
    PollOptionOut,
    PollOut,
    PollVoteIn,
    PublicUserOut,
    ReactionGroup,
    ReactionSet,
    ReadState,
    ReplyPreview,
    UploadStart,
    UploadTicket,
)

router = APIRouter(prefix="/chats", tags=["chats"])
log = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB upload limit (stored version is much smaller)
MAX_CAPTION = 1000


def get_member_chat(db: Session, chat_id: int, user: User) -> Chat:
    """Return the chat if `user` is a member; otherwise 404 (don't reveal it exists)."""
    chat = db.scalar(
        select(Chat)
        .join(ChatMember, ChatMember.chat_id == Chat.id)
        .where(Chat.id == chat_id, ChatMember.user_id == user.id)
    )
    if chat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


def get_postable_chat(db: Session, chat_id: int, user: User) -> Chat:
    """A chat I'm in AND may write to: only organizers/admins post in Announcements."""
    chat = get_member_chat(db, chat_id, user)
    if chat.kind == "announcements" and user.role not in POSTING_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only organizers can post announcements")
    return chat


def name_of(user: User) -> str:
    return user.display_name or user.username


def add_system_message(db: Session, chat_id: int, actor: User, text: str) -> Message:
    """Record a group event ("Alice added Bob") in the chat history."""
    message = Message(chat_id=chat_id, sender_id=actor.id, kind="system", text=text)
    db.add(message)
    return message


def member_ids(db: Session, chat_id: int) -> list[int]:
    return list(db.scalars(select(ChatMember.user_id).where(ChatMember.chat_id == chat_id)))


QUOTE_LENGTH = 200
EDIT_WINDOW = timedelta(minutes=15)
MAX_PINS = 3
# @username (usernames: lowercase letters, digits, underscore; 3-30). Not inside emails (a@b).
MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9_]{3,30})(?!\w)")


def mentioned_ids(db: Session, message: Message, members: list[int]) -> list[int]:
    """Members named with @username in a text/caption (never the sender)."""
    names = {n.lower() for n in MENTION_RE.findall(message.text or "")}
    if not names or message.kind == "system":
        return []
    return list(db.scalars(select(User.id).where(
        func.lower(User.username).in_(names), User.id.in_(members), User.id != message.sender_id,
    )))


def polls_out(db: Session, ids: list[int], me: User | None) -> dict[int, PollOut]:
    """Poll results for these poll messages (3 queries for the whole page)."""
    if not ids:
        return {}
    polls = {p.message_id: p for p in db.scalars(select(Poll).where(Poll.message_id.in_(ids)))}
    options: dict[int, list[PollOption]] = {}
    for o in db.scalars(select(PollOption).where(PollOption.message_id.in_(ids)).order_by(PollOption.position)):
        options.setdefault(o.message_id, []).append(o)
    voters: dict[int, list[int]] = {}
    voted: dict[int, set[int]] = {}
    for v in db.scalars(select(PollVote).where(PollVote.message_id.in_(ids))):
        voters.setdefault(v.option_id, []).append(v.user_id)
        voted.setdefault(v.message_id, set()).add(v.user_id)
    now = datetime.now(timezone.utc)
    out = {}
    for mid, p in polls.items():
        out[mid] = PollOut(
            multiple=p.multiple,
            anonymous=p.anonymous,
            closes_at=p.closes_at,
            closed=p.closes_at is not None and p.closes_at <= now,
            total_voters=len(voted.get(mid, ())),
            options=[
                PollOptionOut(
                    id=o.id, text=o.text, votes=len(voters.get(o.id, [])),
                    voter_ids=[] if p.anonymous else voters.get(o.id, []),
                )
                for o in options.get(mid, [])
            ],
            my_votes=None if me is None else [o.id for o in options.get(mid, []) if me.id in voters.get(o.id, [])],
        )
    return out


def messages_out(db: Session, messages: list[Message], me: User | None = None) -> list[MessageOut]:
    """Turn messages into API objects.

    Reply quotes and reactions are attached with one extra query each for the whole
    page (never one query per message).
    """
    reply_ids = {m.reply_to_id for m in messages if m.reply_to_id}
    originals = (
        {o.id: o for o in db.scalars(select(Message).where(Message.id.in_(reply_ids)))}
        if reply_ids
        else {}
    )
    reactions: dict[int, dict[str, list[int]]] = {}
    if messages:
        rows = db.scalars(
            select(Reaction)
            .where(Reaction.message_id.in_([m.id for m in messages]))
            .order_by(Reaction.created_at)
        )
        for r in rows:
            reactions.setdefault(r.message_id, {}).setdefault(r.emoji, []).append(r.user_id)
    polls = polls_out(db, [m.id for m in messages if m.kind == "poll" and not m.deleted_at], me)
    outs = []
    for m in messages:
        out = MessageOut.model_validate(m)
        if m.media_key and not m.deleted_at:
            # Files always download (never rendered by the browser); videos play inline.
            out.media_url = storage.presigned_url(
                m.media_key, m.media_name if m.kind == "file" else None
            )
            if m.kind == "video":
                out.download_url = storage.presigned_url(m.media_key, m.media_name or "video")
            if m.thumb_key:
                out.thumb_url = storage.presigned_url(m.thumb_key)
        out.reactions = [
            ReactionGroup(emoji=emoji, user_ids=ids)
            for emoji, ids in reactions.get(m.id, {}).items()
        ]
        out.poll = polls.get(m.id)
        original = originals.get(m.reply_to_id)
        if original is not None:
            out.reply_to = ReplyPreview(
                id=original.id,
                sender_id=original.sender_id,
                kind=original.kind,
                text="" if original.deleted_at else original.text[:QUOTE_LENGTH],
                deleted=original.deleted_at is not None,
            )
        outs.append(out)
    return outs


def notification_for(db: Session, message: Message) -> dict:
    """Title/body for a push notification (what the lock screen shows)."""
    chat = db.get(Chat, message.chat_id)
    sender = db.get(User, message.sender_id)
    sender_name = name_of(sender) if sender else "Someone"
    if message.kind == "image":
        body = f"📷 {message.text}" if message.text else "📷 Photo"
    elif message.kind == "voice":
        body = "🎤 Voice message"
    elif message.kind == "video":
        body = f"🎥 {message.text}" if message.text else "🎥 Video"
    elif message.kind == "file":
        body = f"📎 {message.media_name}"
    elif message.kind == "poll":
        body = f"📊 {message.text}"
    else:
        body = message.text[:200]
    return {
        "title": f"{sender_name} @ {chat.name}" if chat.is_group else sender_name,
        "body": body,
        "chat_id": message.chat_id,
        "url": "/radio" if chat.kind == "radio" else f"/chats/{message.chat_id}",
        "tag": f"chat-{message.chat_id}",  # one notification per chat, updated in place
    }


def broadcast_message(db: Session, message: Message, event: str = "message.new") -> MessageOut:
    """After commit: deliver the saved message.

    - Open apps get it instantly over their WebSocket.
    - Members with the app closed (no open socket) get a push notification.
    """
    db.refresh(message)  # make sure id / created_at from the database are loaded
    out = messages_out(db, [message])[0]
    chat = db.get(Chat, message.chat_id)
    members = member_ids(db, message.chat_id)
    # chat_kind: organizers' apps keep Help Desk threads out of the chat list (inbox instead).
    publish(members, {"type": event, "message": out.model_dump(mode="json"), "chat_kind": chat.kind})
    if event == "message.new" and message.kind != "system":
        mentioned = mentioned_ids(db, message, members)
        offline = [u for u in members if u != message.sender_id and not manager.is_online(u)]
        if chat.kind == "support":
            offline = support_push_targets(db, chat, message, offline)
        offline = [u for u in offline if u not in mentioned]  # they get the mention push instead
        if offline:
            send_push(offline, notification_for(db, message))
        if mentioned:  # a mention always pushes, even with the app open
            note = notification_for(db, message)
            note["title"] = f"@ {note['title']} mentioned you"
            note["tag"] = f"mention-{message.id}"
            send_push(mentioned, note)
    return out


def support_push_targets(db: Session, chat: Chat, message: Message, offline: list[int]) -> list[int]:
    """Help Desk: a question pushes organizers (+ teammates); an answer pushes only the team.

    A new question also reopens a resolved thread.
    """
    sender = db.get(User, message.sender_id)
    if sender.role in POSTING_ROLES:
        organizers = set(db.scalars(select(User.id).where(User.role.in_(POSTING_ROLES))))
        return [u for u in offline if u not in organizers]
    if chat.resolved_at is not None:
        chat.resolved_at = chat.resolved_by = None
        db.commit()
        publish(member_ids(db, chat.id), {"type": "support.changed", "chat_id": chat.id})
    return offline


def get_own_message(db: Session, chat_id: int, message_id: int, me: User) -> Message:
    """A message in this chat that I sent and that isn't deleted (404 / 403 otherwise)."""
    get_member_chat(db, chat_id, me)
    message = db.get(Message, message_id)
    if message is None or message.chat_id != chat_id or message.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    if message.sender_id != me.id or message.kind == "system":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only change your own messages")
    return message


def last_message_of(db: Session, chat_id: int) -> Message | None:
    return db.scalar(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id.desc()).limit(1)
    )


def build_chat_outs(
    db: Session, chats: list[Chat], me: User, last_messages: dict[int, Message]
) -> list[ChatOut]:
    """Attach members, read positions and my unread count to every chat.

    Two queries in total, however many chats there are (no query per chat).
    """
    chat_ids = [c.id for c in chats]
    members: dict[int, list[tuple[ChatMember, User]]] = {cid: [] for cid in chat_ids}
    unread: dict[int, int] = {}
    if chat_ids:
        rows = db.execute(
            select(ChatMember, User)
            .join(User, User.id == ChatMember.user_id)
            .where(ChatMember.chat_id.in_(chat_ids))
            .order_by(ChatMember.joined_at, User.id)
        )
        for cm, user in rows:
            members[cm.chat_id].append((cm, user))
        # Unread = messages from others, newer than my read position (system events don't count).
        unread = dict(
            db.execute(
                select(Message.chat_id, func.count())
                .join(
                    ChatMember,
                    (ChatMember.chat_id == Message.chat_id) & (ChatMember.user_id == me.id),
                )
                .where(
                    Message.chat_id.in_(chat_ids),
                    Message.sender_id != me.id,
                    Message.kind != "system",
                    Message.id > func.coalesce(ChatMember.last_read_message_id, 0),
                )
                .group_by(Message.chat_id)
            ).all()
        )

    outs = []
    for c in chats:
        member_outs = [PublicUserOut.from_user(u) for _, u in members[c.id]]
        other = next((m for m in member_outs if m.id != me.id), None)
        last = last_messages.get(c.id)
        outs.append(
            ChatOut(
                id=c.id,
                is_group=c.is_group,
                kind=c.kind,
                team_id=c.team_id,
                name=c.name,
                other_user=None if c.is_group else other,
                members=member_outs,
                last_message=MessageOut.model_validate(last) if last else None,
                unread_count=unread.get(c.id, 0),
                read_state=[
                    ReadState(user_id=cm.user_id, last_read_message_id=cm.last_read_message_id)
                    for cm, _ in members[c.id]
                ],
            )
        )
    return outs


def chat_out(db: Session, chat: Chat, me: User) -> ChatOut:
    last = last_message_of(db, chat.id)
    return build_chat_outs(db, [chat], me, {chat.id: last} if last else {})[0]


def get_member_group(db: Session, chat_id: int, user: User) -> Chat:
    chat = get_member_chat(db, chat_id, user)
    if not chat.is_group:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This is not a group chat")
    if chat.kind != "group":  # Announcements / team groups are managed by the system
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This chat is managed by the organizers")
    return chat


def load_users(db: Session, ids: list[int]) -> list[User]:
    """Users for the given ids (in that order); 404 if any id doesn't exist."""
    unique_ids = list(dict.fromkeys(ids))
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(unique_ids)))}
    missing = [i for i in unique_ids if i not in users]
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"User not found: {missing[0]}")
    return [users[i] for i in unique_ids]


@router.post("/direct", response_model=ChatOut)
def open_direct_chat(
    body: DirectChatCreate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get the 1-to-1 chat with another user, creating it the first time."""
    if body.user_id == me.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't start a chat with yourself")
    other = db.get(User, body.user_id)
    if other is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    low, high = sorted((me.id, other.id))
    key = f"{low}:{high}"
    chat = db.scalar(select(Chat).where(Chat.direct_key == key))
    if chat is None:
        try:
            chat = Chat(is_group=False, kind="direct", direct_key=key)
            db.add(chat)
            db.flush()  # sends the INSERT now, so we get chat.id
            db.add_all(
                [ChatMember(chat_id=chat.id, user_id=low), ChatMember(chat_id=chat.id, user_id=high)]
            )
            db.commit()
        except IntegrityError:  # the other person created it at the same moment
            db.rollback()
            chat = db.scalar(select(Chat).where(Chat.direct_key == key))

    return chat_out(db, chat, me)


@router.post("/group", response_model=ChatOut, status_code=status.HTTP_201_CREATED)
def create_group(
    body: GroupCreate,
    me: User = Depends(require_role("admin")),  # JAGP decision: only admins create groups
    db: Session = Depends(get_db),
):
    others = [u for u in load_users(db, body.member_ids) if u.id != me.id]
    if not others:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add at least one other person")
    chat = Chat(is_group=True, kind="group", name=body.name)
    db.add(chat)
    db.flush()
    db.add_all([ChatMember(chat_id=chat.id, user_id=u.id) for u in [me, *others]])
    # A first (system) message makes the group show up in everyone's chat list right away.
    event = add_system_message(db, chat.id, me, f"{name_of(me)} created the group “{body.name}”")
    db.commit()
    broadcast_message(db, event)
    return chat_out(db, chat, me)


@router.patch("/{chat_id}", response_model=ChatOut)
def rename_group(
    chat_id: int,
    body: GroupRename,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = get_member_group(db, chat_id, me)
    if body.name != chat.name:
        chat.name = body.name
        event = add_system_message(db, chat.id, me, f"{name_of(me)} renamed the group to “{body.name}”")
        db.commit()
        broadcast_message(db, event)
    return chat_out(db, chat, me)


@router.post("/{chat_id}/members", response_model=ChatOut)
def add_members(
    chat_id: int,
    body: MembersAdd,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Any member can add people (simple rules for a small friends group)."""
    chat = get_member_group(db, chat_id, me)
    current = set(db.scalars(select(ChatMember.user_id).where(ChatMember.chat_id == chat.id)))
    new = [u for u in load_users(db, body.user_ids) if u.id not in current]
    if new:
        latest = db.scalar(select(func.max(Message.id)).where(Message.chat_id == chat.id))
        db.add_all(
            [ChatMember(chat_id=chat.id, user_id=u.id, last_read_message_id=latest) for u in new]
        )
        names = ", ".join(name_of(u) for u in new)
        event = add_system_message(db, chat.id, me, f"{name_of(me)} added {names}")
        db.commit()
        broadcast_message(db, event)  # includes the new members
    return chat_out(db, chat, me)


@router.delete("/{chat_id}/members/me", status_code=status.HTTP_204_NO_CONTENT)
def leave_group(chat_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chat = get_member_group(db, chat_id, me)
    db.execute(
        ChatMember.__table__.delete().where(
            ChatMember.chat_id == chat.id, ChatMember.user_id == me.id
        )
    )
    remaining = db.scalar(
        select(func.count()).select_from(ChatMember).where(ChatMember.chat_id == chat.id)
    )
    event = None
    if remaining == 0:
        db.delete(chat)  # last one out: remove the group and its messages
    else:
        event = add_system_message(db, chat.id, me, f"{name_of(me)} left")
    db.commit()
    if event is not None:
        broadcast_message(db, event)
    publish([me.id], {"type": "chat.removed", "chat_id": chat_id})  # my other devices


@router.post("/{chat_id}/read")
def mark_read(
    chat_id: int,
    body: MarkRead,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Move my read position forward to `message_id` (never backwards) and tell the others."""
    member = db.get(ChatMember, (chat_id, me.id))
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    latest = db.scalar(select(func.max(Message.id)).where(Message.chat_id == chat_id)) or 0
    target = min(body.message_id, latest)  # can't read messages that don't exist
    if target > (member.last_read_message_id or 0):
        member.last_read_message_id = target
        db.commit()
        publish(
            member_ids(db, chat_id),
            {"type": "read", "chat_id": chat_id, "user_id": me.id, "message_id": target},
        )
    return {"last_read_message_id": member.last_read_message_id}


@router.get("", response_model=list[ChatOut])
def list_my_chats(me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """My chats, Announcements first, then most recent activity first.

    Like WhatsApp, a DM or group appears only once it has a message; Announcements and
    team groups appear right away, even while still empty.
    """
    # Last message of each of MY chats: one backward index lookup per chat (LATERAL ... LIMIT 1
    # on ix_messages_chat_id_id), instead of grouping every message in the database.
    last = aliased(
        Message,
        select(Message).where(Message.chat_id == Chat.id).order_by(Message.id.desc()).limit(1)
        .lateral("last_message"),
    )
    rows = db.execute(
        select(Chat, last)
        .join(ChatMember, (ChatMember.chat_id == Chat.id) & (ChatMember.user_id == me.id))
        .outerjoin(last, true())
        .where(last.id.is_not(None) | Chat.kind.in_(("announcements", "team", "radio")))
        # Organizers see Help Desk threads in their inbox (/support/inbox), not here.
        .where(Chat.kind != "support" if me.role in POSTING_ROLES else true())
        .order_by((Chat.kind == "announcements").desc(), last.id.desc().nulls_last())
    ).all()
    chats = [chat for chat, _ in rows]
    return build_chat_outs(db, chats, me, {chat.id: msg for chat, msg in rows if msg})


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(chat_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    out = chat_out(db, get_member_chat(db, chat_id, me), me)
    out.pinned = messages_out(db, list(db.scalars(
        select(Message).where(Message.chat_id == chat_id, Message.pinned_at.is_not(None))
        .order_by(Message.pinned_at)
    )))
    return out


def check_can_pin(chat: Chat, me: User) -> None:
    """Announcements: organizers/admins. Radio: nobody. Groups, team groups, DMs: any member."""
    if chat.kind == "radio" or (chat.kind == "announcements" and me.role not in POSTING_ROLES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't pin messages in this chat")


@router.put("/{chat_id}/messages/{message_id}/pin", response_model=MessageOut)
def pin_message(chat_id: int, message_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chat = get_member_chat(db, chat_id, me)
    check_can_pin(chat, me)
    message = get_reactable_message(db, chat_id, message_id, me)
    if message.pinned_at is None:
        # Lock the chat row: two people pinning at once can't make it 4 pins.
        db.scalar(select(Chat.id).where(Chat.id == chat_id).with_for_update())
        pins = db.scalar(select(func.count()).select_from(Message).where(
            Message.chat_id == chat_id, Message.pinned_at.is_not(None)))
        if pins >= MAX_PINS:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Up to {MAX_PINS} pinned messages. Unpin one first.")
        message.pinned_at, message.pinned_by = datetime.now(timezone.utc), me.id
        db.commit()
    return broadcast_message(db, message, "message.updated")


@router.delete("/{chat_id}/messages/{message_id}/pin", response_model=MessageOut)
def unpin_message(chat_id: int, message_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chat = get_member_chat(db, chat_id, me)
    check_can_pin(chat, me)
    message = get_reactable_message(db, chat_id, message_id, me)
    if message.pinned_at is not None:
        message.pinned_at = message.pinned_by = None
        db.commit()
    return broadcast_message(db, message, "message.updated")


@router.get("/{chat_id}/messages", response_model=list[MessageOut])
def list_messages(
    chat_id: int,
    before_id: int | None = Query(default=None, description="Load messages older than this id"),
    after_id: int | None = Query(default=None, description="Load messages newer than this id"),
    limit: int = Query(default=50, ge=1, le=100),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """One page of history, returned oldest -> newest (the order the UI shows them).

    Cursor pagination with `before_id` / `after_id` (not page numbers), so new messages arriving
    while you scroll back never shift the pages and cause duplicates or gaps.
    """
    get_member_chat(db, chat_id, me)
    query = select(Message).where(Message.chat_id == chat_id)
    if after_id is not None:
        # Scrolling down from an older window (opened from a search result).
        query = query.where(Message.id > after_id)
        if before_id is not None:
            query = query.where(Message.id < before_id)
        return messages_out(db, db.scalars(query.order_by(Message.id).limit(limit)).all(), me)
    if before_id is not None:
        query = query.where(Message.id < before_id)
    newest_first = db.scalars(query.order_by(Message.id.desc()).limit(limit)).all()
    return messages_out(db, list(reversed(newest_first)), me)


@router.post("/{chat_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def send_message(
    chat_id: int,
    body: MessageCreate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_postable_chat(db, chat_id, me)
    check_reply_target(db, chat_id, body.reply_to_id)
    message = Message(
        chat_id=chat_id, sender_id=me.id, text=body.text, reply_to_id=body.reply_to_id
    )
    db.add(message)
    db.commit()
    return broadcast_message(db, message)  # also reaches my other devices


def check_reply_target(db: Session, chat_id: int, reply_to_id: int | None) -> None:
    if reply_to_id is None:
        return
    original = db.get(Message, reply_to_id)
    if (
        original is None
        or original.chat_id != chat_id
        or original.kind == "system"
        or original.deleted_at is not None
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Can't reply to that message")


@router.post(
    "/{chat_id}/messages/image", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
def send_image(
    chat_id: int,
    file: UploadFile = File(...),
    caption: str = Form(default="", max_length=MAX_CAPTION),
    reply_to_id: int | None = Form(default=None),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a photo (with optional caption). Stored resized as WebP, metadata stripped."""
    get_postable_chat(db, chat_id, me)
    check_reply_target(db, chat_id, reply_to_id)
    data = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image must be 10 MB or smaller")
    try:
        image, width, height = make_chat_image(data)
    except InvalidImage as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))

    key = f"chats/{chat_id}/{uuid.uuid4().hex}.webp"
    storage.upload_bytes(key, image, "image/webp")
    message = Message(
        chat_id=chat_id,
        sender_id=me.id,
        kind="image",
        text=caption.strip(),
        reply_to_id=reply_to_id,
        media_key=key,
        media_width=width,
        media_height=height,
    )
    db.add(message)
    try:
        db.commit()
    except Exception:
        storage.delete_object(key)  # don't leave an orphan file behind
        raise
    return broadcast_message(db, message)


@router.post(
    "/{chat_id}/messages/voice", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
def send_voice(
    chat_id: int,
    file: UploadFile = File(...),
    duration_ms: int = Form(..., ge=1, le=MAX_VOICE_MS),
    reply_to_id: int | None = Form(default=None),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send a voice note recorded in the browser (stored as-is after a format check)."""
    get_postable_chat(db, chat_id, me)
    check_reply_target(db, chat_id, reply_to_id)
    data = file.file.read(MAX_VOICE_BYTES + 1)
    if len(data) > MAX_VOICE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Voice note is too long")
    try:
        content_type, ext = detect_audio(data)
    except InvalidAudio as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))

    key = f"chats/{chat_id}/{uuid.uuid4().hex}.{ext}"
    storage.upload_bytes(key, data, content_type)
    message = Message(
        chat_id=chat_id,
        sender_id=me.id,
        kind="voice",
        text="",
        reply_to_id=reply_to_id,
        media_key=key,
        media_type=content_type,
        media_duration_ms=duration_ms,
    )
    db.add(message)
    try:
        db.commit()
    except Exception:
        storage.delete_object(key)
        raise
    return broadcast_message(db, message)


@router.post("/{chat_id}/uploads", response_model=UploadTicket)
def start_upload(
    chat_id: int,
    body: UploadStart,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Step 1 of a video/file: a short-lived link to upload straight to storage.

    The API never holds the file. The link only accepts exactly `size` bytes of the
    allowed type; step 2 (POST .../messages/media) checks the stored object.
    """
    get_postable_chat(db, chat_id, me)
    try:
        ext = media.check_new(body.kind, body.name, body.size)
    except media.InvalidUpload as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    types, _ = media.limits(body.kind)
    key = media.new_key(chat_id, me.id, ext)
    disposition = media.content_disposition(body.name) if body.kind == "file" else None
    ticket = UploadTicket(key=key, upload=storage.presigned_put(key, body.size, types[ext], disposition))
    if body.kind == "video" and body.thumb_size:
        if body.thumb_size > media.MAX_THUMB_BYTES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Thumbnail is too large")
        ticket.thumb = storage.presigned_put(media.thumb_key(key), body.thumb_size, "image/jpeg")
    return ticket


@router.post(
    "/{chat_id}/messages/media", response_model=MessageOut, status_code=status.HTTP_201_CREATED
)
def send_media(
    chat_id: int,
    body: MediaCreate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Step 2 of a video/file: check the uploaded object, then create the message."""
    get_postable_chat(db, chat_id, me)
    check_reply_target(db, chat_id, body.reply_to_id)
    try:
        kind, ext = media.kind_of_key(body.key, chat_id, me.id)
        size = media.check_upload(body.key, kind, ext)
    except media.InvalidUpload as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))
    thumb = media.thumb_key(body.key) if kind == "video" and body.has_thumb else None
    if thumb and not media.check_thumb(thumb):
        thumb = None
    video = kind == "video"
    message = Message(
        chat_id=chat_id,
        sender_id=me.id,
        kind=kind,
        text=body.caption.strip(),
        reply_to_id=body.reply_to_id,
        media_key=body.key,
        media_type=media.limits(kind)[0][ext],
        media_name=media.safe_name(body.name, ext),
        media_size=size,
        thumb_key=thumb,
        media_width=body.width if video else None,
        media_height=body.height if video else None,
        media_duration_ms=min(body.duration_ms, media.MAX_VIDEO_MS) if video and body.duration_ms else None,
    )
    db.add(message)
    db.commit()
    return broadcast_message(db, message)


@router.patch("/{chat_id}/messages/{message_id}", response_model=MessageOut)
def edit_message(
    chat_id: int,
    message_id: int,
    body: MessageEdit,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change the text of my own message, within 15 minutes of sending it."""
    message = get_own_message(db, chat_id, message_id, me)
    if message.kind != "text":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only text messages can be edited")
    if datetime.now(timezone.utc) - message.created_at > EDIT_WINDOW:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Messages can only be edited within 15 minutes"
        )
    if body.text != message.text:
        message.text = body.text
        message.edited_at = datetime.now(timezone.utc)
        db.commit()
        return broadcast_message(db, message, "message.updated")
    return messages_out(db, [message])[0]


@router.delete("/{chat_id}/messages/{message_id}", response_model=MessageOut)
def delete_message(
    chat_id: int,
    message_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete my message for everyone (soft delete: content wiped, row kept).

    Admins may delete ANY message (moderation), even in chats they aren't in.
    """
    if me.role == "admin":
        message = db.get(Message, message_id)
        if (
            message is None
            or message.chat_id != chat_id
            or message.deleted_at is not None
            or message.kind == "system"
        ):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    else:
        message = get_own_message(db, chat_id, message_id, me)
    media_key, thumb = message.media_key, message.thumb_key
    message.text = ""
    message.reply_to_id = None
    message.media_key = None
    message.thumb_key = None
    message.pinned_at = message.pinned_by = None
    message.deleted_at = datetime.now(timezone.utc)
    db.execute(Reaction.__table__.delete().where(Reaction.message_id == message.id))
    db.commit()
    # Forwarded copies share the same file: only remove it when nothing uses it any more.
    if media_key and not db.scalar(select(Message.id).where(Message.media_key == media_key).limit(1)):
        for key in filter(None, (media_key, thumb)):
            try:
                storage.delete_object(key)
            except Exception:
                log.warning("Could not delete media %s", key, exc_info=True)
    return broadcast_message(db, message, "message.updated")


def get_reactable_message(db: Session, chat_id: int, message_id: int, me: User) -> Message:
    get_member_chat(db, chat_id, me)
    message = db.get(Message, message_id)
    if (
        message is None
        or message.chat_id != chat_id
        or message.kind == "system"
        or message.deleted_at is not None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return message


@router.put("/{chat_id}/messages/{message_id}/reaction", response_model=MessageOut)
def set_reaction(
    chat_id: int,
    message_id: int,
    body: ReactionSet,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """React to a message. One reaction per person: a new emoji replaces the old one."""
    message = get_reactable_message(db, chat_id, message_id, me)
    existing = db.get(Reaction, (message.id, me.id))
    if existing is None:
        db.add(Reaction(message_id=message.id, user_id=me.id, emoji=body.emoji))
    else:
        existing.emoji = body.emoji
    db.commit()
    return broadcast_message(db, message, "message.updated")


@router.delete("/{chat_id}/messages/{message_id}/reaction", response_model=MessageOut)
def remove_reaction(
    chat_id: int,
    message_id: int,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    message = get_reactable_message(db, chat_id, message_id, me)
    existing = db.get(Reaction, (message.id, me.id))
    if existing is not None:
        db.delete(existing)
        db.commit()
    return broadcast_message(db, message, "message.updated")


@router.post(
    "/{chat_id}/messages/{message_id}/forward",
    response_model=list[MessageOut],
    status_code=status.HTTP_201_CREATED,
)
def forward_message(
    chat_id: int,
    message_id: int,
    body: ForwardRequest,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Copy a message into other chats I'm in, marked as forwarded."""
    get_member_chat(db, chat_id, me)
    original = db.get(Message, message_id)
    if (
        original is None
        or original.chat_id != chat_id
        or original.kind == "system"
        or original.deleted_at is not None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    if original.kind == "poll":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Polls can't be forwarded")
    targets = [get_postable_chat(db, target_id, me) for target_id in dict.fromkeys(body.chat_ids)]
    copies = [
        Message(
            chat_id=target.id,
            sender_id=me.id,
            kind=original.kind,
            text=original.text,
            media_key=original.media_key,  # same stored file, no copy needed
            media_width=original.media_width,
            media_height=original.media_height,
            media_type=original.media_type,
            media_duration_ms=original.media_duration_ms,
            media_name=original.media_name,
            media_size=original.media_size,
            thumb_key=original.thumb_key,
            forwarded=True,
        )
        for target in targets
    ]
    db.add_all(copies)
    db.commit()
    return [broadcast_message(db, copy) for copy in copies]


# ---------- Polls (P10.7) ----------

def get_poll_chat(db: Session, chat_id: int, me: User) -> Chat:
    """Polls live in groups, team groups and Announcements (Announcements: organizers only)."""
    chat = get_postable_chat(db, chat_id, me)
    if chat.kind not in ("group", "team", "announcements"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Polls are for groups, team groups and Announcements")
    return chat


@router.post("/{chat_id}/polls", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def create_poll(chat_id: int, body: PollCreate, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    get_poll_chat(db, chat_id, me)
    if body.closes_at is not None and body.closes_at <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The closing time must be in the future")
    message = Message(chat_id=chat_id, sender_id=me.id, kind="poll", text=body.question)
    db.add(message)
    db.flush()
    db.add(Poll(message_id=message.id, multiple=body.multiple, anonymous=body.anonymous, closes_at=body.closes_at))
    db.flush()
    db.add_all([PollOption(message_id=message.id, position=i, text=t) for i, t in enumerate(body.options)])
    db.commit()
    broadcast_message(db, message)
    return messages_out(db, [message], me)[0]


@router.put("/{chat_id}/polls/{message_id}/vote", response_model=MessageOut)
def vote(
    chat_id: int, message_id: int, body: PollVoteIn,
    me: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Replace my choices (empty list = take my vote back). Any member may vote, until it closes."""
    message = get_reactable_message(db, chat_id, message_id, me)
    # Lock the poll row: my two quick taps can't both insert votes.
    poll = db.scalar(select(Poll).where(Poll.message_id == message.id).with_for_update())
    if poll is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Poll not found")
    if poll.closes_at is not None and poll.closes_at <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_409_CONFLICT, "This poll is closed")
    chosen = list(dict.fromkeys(body.option_ids))
    if len(chosen) > 1 and not poll.multiple:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pick one option")
    valid = set(db.scalars(select(PollOption.id).where(PollOption.message_id == message.id)))
    if not set(chosen) <= valid:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown option")
    db.execute(PollVote.__table__.delete().where(PollVote.message_id == message.id, PollVote.user_id == me.id))
    db.add_all([PollVote(option_id=o, user_id=me.id, message_id=message.id) for o in chosen])
    db.commit()
    broadcast_message(db, message, "message.updated")  # results for everyone (without my_votes)
    return messages_out(db, [message], me)[0]

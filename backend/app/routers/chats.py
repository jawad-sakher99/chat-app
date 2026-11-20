from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Chat, ChatMember, Message, User
from app.schemas import ChatOut, DirectChatCreate, MessageCreate, MessageOut, PublicUserOut

router = APIRouter(prefix="/chats", tags=["chats"])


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


def build_chat_outs(
    db: Session, chats: list[Chat], me: User, last_messages: dict[int, Message]
) -> list[ChatOut]:
    """Attach 'the other person' to each 1-to-1 chat with a single query."""
    chat_ids = [c.id for c in chats]
    others: dict[int, User] = {}
    if chat_ids:
        rows = db.execute(
            select(ChatMember.chat_id, User)
            .join(User, User.id == ChatMember.user_id)
            .where(ChatMember.chat_id.in_(chat_ids), ChatMember.user_id != me.id)
        )
        others = {chat_id: user for chat_id, user in rows}

    return [
        ChatOut(
            id=c.id,
            is_group=c.is_group,
            name=c.name,
            other_user=PublicUserOut.from_user(others[c.id])
            if not c.is_group and c.id in others
            else None,
            last_message=MessageOut.model_validate(last_messages[c.id])
            if c.id in last_messages
            else None,
        )
        for c in chats
    ]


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
            chat = Chat(is_group=False, direct_key=key)
            db.add(chat)
            db.flush()  # sends the INSERT now, so we get chat.id
            db.add_all(
                [ChatMember(chat_id=chat.id, user_id=low), ChatMember(chat_id=chat.id, user_id=high)]
            )
            db.commit()
        except IntegrityError:  # the other person created it at the same moment
            db.rollback()
            chat = db.scalar(select(Chat).where(Chat.direct_key == key))

    last = db.scalar(
        select(Message).where(Message.chat_id == chat.id).order_by(Message.id.desc()).limit(1)
    )
    return build_chat_outs(db, [chat], me, {chat.id: last} if last else {})[0]


@router.get("", response_model=list[ChatOut])
def list_my_chats(me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """My chats that have at least one message, most recent activity first.

    (Like WhatsApp: opening a chat without writing doesn't make it appear for anyone.)
    """
    last_ids = (
        select(Message.chat_id, func.max(Message.id).label("last_id"))
        .group_by(Message.chat_id)
        .subquery()
    )
    rows = db.execute(
        select(Chat, Message)
        .join(ChatMember, (ChatMember.chat_id == Chat.id) & (ChatMember.user_id == me.id))
        .join(last_ids, last_ids.c.chat_id == Chat.id)
        .join(Message, Message.id == last_ids.c.last_id)
        .order_by(Message.id.desc())
    ).all()
    chats = [chat for chat, _ in rows]
    return build_chat_outs(db, chats, me, {chat.id: msg for chat, msg in rows})


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(chat_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    chat = get_member_chat(db, chat_id, me)
    last = db.scalar(
        select(Message).where(Message.chat_id == chat.id).order_by(Message.id.desc()).limit(1)
    )
    return build_chat_outs(db, [chat], me, {chat.id: last} if last else {})[0]


@router.get("/{chat_id}/messages", response_model=list[MessageOut])
def list_messages(
    chat_id: int,
    before_id: int | None = Query(default=None, description="Load messages older than this id"),
    limit: int = Query(default=50, ge=1, le=100),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """One page of history, returned oldest -> newest (the order the UI shows them).

    Cursor pagination with `before_id` (not page numbers), so new messages arriving
    while you scroll back never shift the pages and cause duplicates or gaps.
    """
    get_member_chat(db, chat_id, me)
    query = select(Message).where(Message.chat_id == chat_id)
    if before_id is not None:
        query = query.where(Message.id < before_id)
    newest_first = db.scalars(query.order_by(Message.id.desc()).limit(limit)).all()
    return list(reversed(newest_first))


@router.post("/{chat_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def send_message(
    chat_id: int,
    body: MessageCreate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_member_chat(db, chat_id, me)
    message = Message(chat_id=chat_id, sender_id=me.id, text=body.text)
    db.add(message)
    db.commit()
    db.refresh(message)  # load id and created_at set by the database
    return message

"""Message search across my chats, or inside one chat.

Two matchers, OR-ed so Postgres can combine both GIN indexes (BitmapOr):
- full text ('english'): whole words, stemmed ("racing" finds "race"), ranked first;
- trigram ILIKE: partial words ("autono" finds "autonomous"), for 3+ characters.
Only chats I'm a member of are searched: the membership filter is part of the SQL.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import FTS_CONFIG, ChatMember, Message, User
from app.routers.chats import get_member_chat, name_of
from app.routers.users import _escape_like
from app.schemas import MessageHit, MessageSearchOut

router = APIRouter(prefix="/search", tags=["search"])

PAGE = 20
# A literal (not a bound parameter): the planner can then fold the tsquery to a constant.
CONFIG = literal_column(f"'{FTS_CONFIG}'")


@router.get("/messages", response_model=MessageSearchOut)
def search_messages(
    q: str = Query(min_length=2, max_length=100),
    chat_id: int | None = Query(default=None, description="Search only this chat"),
    offset: int = Query(default=0, ge=0, le=1000),
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    term = q.strip()
    if len(term) < 2:
        return MessageSearchOut(results=[], next_offset=None)
    full_text = Message.search_tsv.op("@@")(func.websearch_to_tsquery(CONFIG, term))
    # Under 3 characters a trigram index can't help (it would scan): whole words only.
    match = full_text
    if len(term) >= 3:
        match = or_(full_text, Message.text.ilike(f"%{_escape_like(term)}%", escape="\\"))

    if chat_id is not None:
        get_member_chat(db, chat_id, me)  # 404 if I'm not in it
        in_scope = Message.chat_id == chat_id
    else:
        in_scope = Message.chat_id.in_(select(ChatMember.chat_id).where(ChatMember.user_id == me.id))

    rows = db.execute(
        select(Message, User)
        .join(User, User.id == Message.sender_id)
        .where(
            in_scope,
            match,
            Message.kind.in_(("text", "image")),  # image captions; not system / voice
            Message.deleted_at.is_(None),
        )
        .order_by(case((full_text, 0), else_=1), Message.id.desc())
        .offset(offset)
        .limit(PAGE + 1)  # one extra row tells us whether there is a next page
    ).all()
    hits = [
        MessageHit(
            id=m.id, chat_id=m.chat_id, sender_id=m.sender_id, sender_name=name_of(u),
            kind=m.kind, text=m.text, created_at=m.created_at,
        )
        for m, u in rows[:PAGE]
    ]
    return MessageSearchOut(results=hits, next_offset=offset + PAGE if len(rows) > PAGE else None)

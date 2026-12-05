"""System-managed chats: the Announcements channel and one group per team.

Nobody joins these by hand: a new user is added to Announcements (and to their team's
group) when the account is created, and a team's group is created with the team.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Chat, ChatMember, Message, Team, User


def announcements(db: Session) -> Chat:
    """The one Announcements chat (created by migration 0014; recreated if missing)."""
    chat = db.scalar(select(Chat).where(Chat.kind == "announcements"))
    if chat is None:
        chat = Chat(is_group=True, kind="announcements", name="Announcements")
        db.add(chat)
        db.flush()
    return chat


def create_team_chat(db: Session, team: Team) -> Chat:
    chat = Chat(is_group=True, kind="team", name=team.name, team_id=team.id)
    db.add(chat)
    db.flush()
    return chat


def _join(db: Session, chat: Chat, user: User) -> None:
    # Start "read up to now": a new member shouldn't open the app to 200 unread messages.
    latest = db.scalar(select(func.max(Message.id)).where(Message.chat_id == chat.id))
    db.add(ChatMember(chat_id=chat.id, user_id=user.id, last_read_message_id=latest))


def join_default_chats(db: Session, user: User) -> None:
    """Add a new user to Announcements and their team's group. Caller commits."""
    db.flush()  # make sure user.id exists
    _join(db, announcements(db), user)
    if user.team_id is not None:
        team_chat = db.scalar(select(Chat).where(Chat.kind == "team", Chat.team_id == user.team_id))
        if team_chat is not None:
            _join(db, team_chat, user)

"""System-managed chats: Announcements, one group per team, and the organizers' Radio.

Nobody joins these by hand: a new user is added to Announcements (and to their team's
group) when the account is created, and a team's group is created with the team.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import POSTING_ROLES, Chat, ChatMember, Message, Team, User


def announcements(db: Session) -> Chat:
    """The one Announcements chat (created by migration 0014; recreated if missing)."""
    chat = db.scalar(select(Chat).where(Chat.kind == "announcements"))
    if chat is None:
        chat = Chat(is_group=True, kind="announcements", name="Announcements")
        db.add(chat)
        db.flush()
    return chat


def radio(db: Session) -> Chat:
    """The one Radio chat (walkie-talkie for organizers + admins; created by migration 0016)."""
    chat = db.scalar(select(Chat).where(Chat.kind == "radio"))
    if chat is None:
        chat = Chat(is_group=True, kind="radio", name="Radio")
        db.add(chat)
        db.flush()
    return chat


def sync_radio(db: Session, user: User) -> None:
    """Radio members = organizers + admins. Call after a role change. Caller commits."""
    chat = radio(db)
    member = db.get(ChatMember, (chat.id, user.id))
    if user.role in POSTING_ROLES and member is None:
        _join(db, chat, user)
    elif user.role not in POSTING_ROLES and member is not None:
        db.delete(member)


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
    sync_radio(db, user)

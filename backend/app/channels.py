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


def sync_support(db: Session, user: User) -> None:
    """Organizers + admins are in every Help Desk thread; others only in their own. Caller commits."""
    db.flush()
    threads = db.scalars(select(Chat).where(Chat.kind == "support")).all()
    mine = {c.id for c in threads if c.support_user_id == user.id or (
        user.team_id is not None and c.support_team_id == user.team_id)}
    current = set(db.scalars(select(ChatMember.chat_id).where(
        ChatMember.user_id == user.id, ChatMember.chat_id.in_([c.id for c in threads]))))
    for chat in threads:
        should = user.role in POSTING_ROLES or chat.id in mine
        if should and chat.id not in current:
            _join(db, chat, user)
        elif not should and chat.id in current:
            db.delete(db.get(ChatMember, (chat.id, user.id)))


def sync_role_chats(db: Session, user: User) -> None:
    """After a role change: Radio and Help Desk memberships. Caller commits."""
    sync_radio(db, user)
    sync_support(db, user)


def support_thread(db: Session, user: User) -> Chat:
    """The user's Help Desk thread (their team's, or their own without a team), created on first use."""
    owner = Chat.support_team_id == user.team_id if user.team_id is not None else Chat.support_user_id == user.id
    chat = db.scalar(select(Chat).where(Chat.kind == "support", owner))
    if chat is not None:
        return chat
    if user.team_id is not None:
        team = db.get(Team, user.team_id)
        chat = Chat(is_group=True, kind="support", name=team.name, support_team_id=team.id)
        askers = db.scalars(select(User).where(User.team_id == team.id, User.role.not_in(POSTING_ROLES)))
    else:
        chat = Chat(is_group=True, kind="support", name=user.display_name or user.username, support_user_id=user.id)
        askers = [user]
    db.add(chat)
    db.flush()
    for u in [*askers, *db.scalars(select(User).where(User.role.in_(POSTING_ROLES)))]:
        _join(db, chat, u)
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
    sync_role_chats(db, user)


def paddock_audience_fits(db: Session, user: User, audience: str | None) -> bool:
    """Does this Paddock person belong in a group shared with `audience`?"""
    if not audience or not user.from_paddock or user.is_banned:
        return False
    if audience == "all":
        return True
    if audience == "organizers":
        return user.role in POSTING_ROLES
    if audience == "participants":
        return user.role == "participant"
    tier = db.scalar(select(Team.tier).where(Team.id == user.team_id)) if user.team_id else None
    return tier == audience  # COCKPIT / AUTONOMA: that tier's team members


def sync_paddock_groups(db: Session, user: User) -> list[int]:
    """Add a Paddock person to every shared group meant for them. Only adds (people may also have been added or have
    left by hand; leaving is respected until an admin changes that group's audience). Caller commits."""
    db.flush()
    groups = db.scalars(select(Chat).where(Chat.kind == "group", Chat.paddock_audience.is_not(None))).all()
    current = set(db.scalars(select(ChatMember.chat_id).where(ChatMember.user_id == user.id)))
    added = []
    for chat in groups:
        if chat.id not in current and paddock_audience_fits(db, user, chat.paddock_audience):
            _join(db, chat, user)
            added.append(chat.id)
    return added


def fill_paddock_group(db: Session, chat: Chat) -> list[int]:
    """After an admin shares a group with Paddock people: add everyone it fits now; returns their ids. Caller commits."""
    if not chat.paddock_audience:
        return []
    current = set(db.scalars(select(ChatMember.user_id).where(ChatMember.chat_id == chat.id)))
    users = db.scalars(select(User).where(User.from_paddock.is_(True), User.is_banned.is_(False))).all()
    added = []
    for u in users:
        if u.id not in current and paddock_audience_fits(db, u, chat.paddock_audience):
            _join(db, chat, u)
            added.append(u.id)
    return added

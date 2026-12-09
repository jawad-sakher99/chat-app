"""Admin-only API (the Admin page). Every route checks the role on the server.

Teams + invite codes, users (role, ban, delete), broadcast, stats.
Deleting any message is in chats.py (admins may delete any message there).
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import channels, storage
from app.database import get_db
from app.deps import get_current_user, require_role
from app.models import (
    FRIEND_CODE_KEY,
    ORGANIZER_CODE_KEY,
    PADDOCK_AUDIENCES,
    ROLES,
    TIERS,
    AppSetting,
    Chat,
    ChatMember,
    Message,
    PushSubscription,
    Team,
    User,
)
from app.push import send_push
from app.realtime import kick, manager, publish
from app.routers.chats import add_system_message, broadcast_message, member_ids, notification_for
from app.security import new_invite_code

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_role("admin"))])

EVENT_TZ = ZoneInfo("Asia/Amman")  # "today" and "per day" in JAGP's local time


def _unique_code(db: Session) -> str:
    """A new invite code that no team, organizer or friend code uses (else signup would pick the wrong role)."""
    while True:
        code = new_invite_code()
        if not db.scalar(select(Team.id).where(Team.invite_code == code)) and not db.scalar(
            select(AppSetting.key).where(AppSetting.key.in_([ORGANIZER_CODE_KEY, FRIEND_CODE_KEY]), AppSetting.value == code)
        ):
            return code


def _clean_name(v: str | None) -> str | None:
    if v is not None and not v.strip():
        raise ValueError("Name can't be empty")
    return v.strip() if v is not None else None


# ---------- Teams ----------

class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)  # also the team group's name (max 50)
    number: int = Field(ge=0, le=9999)
    tier: str = Field(pattern=f"^({'|'.join(TIERS)})$")
    _name = field_validator("name")(_clean_name)


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=50)
    number: int | None = Field(default=None, ge=0, le=9999)
    tier: str | None = Field(default=None, pattern=f"^({'|'.join(TIERS)})$")
    _name = field_validator("name")(_clean_name)


class TeamOut(BaseModel):
    id: int
    name: str
    number: int
    tier: str
    invite_code: str
    member_count: int
    paddock_id: str | None = None


def _team_outs(db: Session, teams: list[Team]) -> list[TeamOut]:
    counts = dict(
        db.execute(
            select(User.team_id, func.count()).where(User.team_id.is_not(None)).group_by(User.team_id)
        ).all()
    )
    return [
        TeamOut(
            id=t.id, name=t.name, number=t.number, tier=t.tier,
            invite_code=t.invite_code, member_count=counts.get(t.id, 0), paddock_id=t.paddock_id,
        )
        for t in teams
    ]


def _get_team(db: Session, team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Team not found")
    return team


def _team_chat(db: Session, team: Team) -> Chat | None:
    return db.scalar(select(Chat).where(Chat.kind == "team", Chat.team_id == team.id))


def _commit_team(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A team with this name or number exists")


@router.get("/teams", response_model=list[TeamOut])
def list_teams(db: Session = Depends(get_db)):
    return _team_outs(db, db.scalars(select(Team).order_by(Team.number)).all())


@router.post("/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
def create_team(body: TeamCreate, db: Session = Depends(get_db)):
    team = Team(name=body.name, number=body.number, tier=body.tier, invite_code=_unique_code(db))
    db.add(team)
    try:
        db.flush()  # get team.id (and hit the unique name/number check) before the chat
        channels.create_team_chat(db, team)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A team with this name or number exists")
    _commit_team(db)
    return _team_outs(db, [team])[0]


@router.patch("/teams/{team_id}", response_model=TeamOut)
def update_team(
    team_id: int,
    body: TeamUpdate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    team = _get_team(db, team_id)
    if team.paddock_id is not None and ((body.name and body.name != team.name) or (body.tier and body.tier != team.tier)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Managed in JAGP Paddock: change it there (paddock.jagp.live)")
    event = None
    if body.name and body.name != team.name:
        team.name = body.name
        chat = _team_chat(db, team)
        if chat is not None:  # the team group follows the team's name
            chat.name = body.name
            event = add_system_message(db, chat.id, me, f"The team was renamed to “{body.name}”")
    if body.number is not None:
        team.number = body.number
    if body.tier is not None:
        team.tier = body.tier
    _commit_team(db)
    if event is not None:
        broadcast_message(db, event)  # members' chat lists pick up the new name
    return _team_outs(db, [team])[0]


@router.post("/teams/{team_id}/invite-code", response_model=TeamOut)
def regenerate_team_code(team_id: int, db: Session = Depends(get_db)):
    """New code; the old one stops working (people who already joined stay in)."""
    team = _get_team(db, team_id)
    team.invite_code = _unique_code(db)
    db.commit()
    return _team_outs(db, [team])[0]


@router.delete("/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_team(team_id: int, db: Session = Depends(get_db)):
    """Delete the team and its group chat. Its members stay, without a team."""
    team = _get_team(db, team_id)
    if team.paddock_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Managed in JAGP Paddock: change it there (paddock.jagp.live)")
    chat = _team_chat(db, team)
    members = member_ids(db, chat.id) if chat else []
    chat_id = chat.id if chat else None
    if chat is not None:
        db.delete(chat)  # messages and memberships go with it (ON DELETE CASCADE)
    db.delete(team)  # users.team_id -> NULL
    db.commit()
    if chat_id is not None:
        publish(members, {"type": "chat.removed", "chat_id": chat_id})


def _setting_code(db: Session, key: str, regenerate: bool = False) -> dict:
    """Organizer / friend code kept in app_settings; created on first read."""
    row = db.get(AppSetting, key)
    if row is None or regenerate:
        row = row or AppSetting(key=key)
        row.value = _unique_code(db)
        db.add(row)
        db.commit()
    return {"invite_code": row.value}


@router.get("/organizer-code")
def organizer_code(db: Session = Depends(get_db)):
    return _setting_code(db, ORGANIZER_CODE_KEY)


@router.post("/organizer-code")
def regenerate_organizer_code(db: Session = Depends(get_db)):
    return _setting_code(db, ORGANIZER_CODE_KEY, regenerate=True)


@router.get("/friend-code")
def friend_code(db: Session = Depends(get_db)):
    return _setting_code(db, FRIEND_CODE_KEY)


@router.post("/friend-code")
def regenerate_friend_code(db: Session = Depends(get_db)):
    return _setting_code(db, FRIEND_CODE_KEY, regenerate=True)


# ---------- Users ----------

class AdminUserOut(BaseModel):
    id: int
    username: str
    display_name: str | None
    email: str
    role: str
    team_id: int | None
    is_banned: bool
    push_enabled: bool  # has at least one device subscribed
    created_at: datetime


class UserUpdate(BaseModel):
    role: str | None = Field(default=None, pattern=f"^({'|'.join(ROLES)})$")
    is_banned: bool | None = None


def _user_outs(db: Session, users: list[User]) -> list[AdminUserOut]:
    with_push = set(db.scalars(
        select(distinct(PushSubscription.user_id))
        .where(PushSubscription.user_id.in_([u.id for u in users]))
    ))
    return [
        AdminUserOut(
            id=u.id, username=u.username, display_name=u.display_name, email=u.email,
            role=u.role, team_id=u.team_id, is_banned=u.is_banned,
            push_enabled=u.id in with_push, created_at=u.created_at,
        )
        for u in users
    ]


def _other_user(db: Session, user_id: int, me: User) -> User:
    if user_id == me.id:  # don't let an admin lock themselves out
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You can't change your own account here")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    limit: int = Query(default=500, ge=1, le=1000),  # bounded; well above JAGP's ~100 users
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    users = db.scalars(
        select(User).order_by(User.created_at.desc(), User.id.desc()).limit(limit).offset(offset)
    ).all()
    return _user_outs(db, users)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    me: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change role and/or ban. The server applies a role change at once; the user's app
    shows it after its next reload. A ban logs them out everywhere right away."""
    user = _other_user(db, user_id, me)
    if body.role is not None:
        user.role = body.role
        channels.sync_role_chats(db, user)  # in/out of the organizers' Radio + Help Desk threads
        channels.sync_paddock_groups(db, user)  # shared groups that fit the new role
    banning = body.is_banned is True and not user.is_banned
    if body.is_banned is not None:
        user.is_banned = body.is_banned
    if banning:  # no more notifications, and every old token dies (also after an unban)
        db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
        user.token_version += 1
    db.commit()
    if banning:
        kick(user.id)
    return _user_outs(db, [user])[0]


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete the account and everything it sent (ON DELETE CASCADE).

    shortcut: images/voice notes they sent stay in storage (orphan files). Fine at this
    size; add a cleanup job if storage ever matters.
    """
    user = _other_user(db, user_id, me)
    chat_ids = list(db.scalars(select(ChatMember.chat_id).where(ChatMember.user_id == user.id)))
    others = set(
        db.scalars(select(ChatMember.user_id).where(ChatMember.chat_id.in_(chat_ids)))
    ) - {user.id}
    db.delete(user)
    db.commit()
    kick(user_id)
    publish(others, {"type": "resync"})  # their chats lost messages/members: re-fetch


# ---------- Broadcast ----------

# ---------- Shared groups for people from JAGP Paddock ----------

class PaddockGroupOut(BaseModel):
    id: int
    name: str | None
    members: int
    paddock_audience: str | None


class PaddockGroupUpdate(BaseModel):
    # all / organizers / participants / COCKPIT / AUTONOMA, or null to stop adding people
    paddock_audience: str | None = Field(default=None, pattern=f"^({'|'.join(PADDOCK_AUDIENCES)})$")


def _group_outs(db: Session, chats: list[Chat]) -> list[PaddockGroupOut]:
    counts = dict(db.execute(
        select(ChatMember.chat_id, func.count()).where(ChatMember.chat_id.in_([c.id for c in chats]))
        .group_by(ChatMember.chat_id)
    ).all())
    return [PaddockGroupOut(id=c.id, name=c.name, members=counts.get(c.id, 0), paddock_audience=c.paddock_audience)
            for c in chats]


@router.get("/groups", response_model=list[PaddockGroupOut])
def list_groups(db: Session = Depends(get_db)):
    """The groups admins made, with who from Paddock joins each one automatically."""
    return _group_outs(db, db.scalars(select(Chat).where(Chat.kind == "group").order_by(Chat.name, Chat.id)).all())


@router.put("/groups/{chat_id}/paddock", response_model=PaddockGroupOut)
def share_group_with_paddock(chat_id: int, body: PaddockGroupUpdate, db: Session = Depends(get_db)):
    """Share a group with people from JAGP Paddock: everyone it fits joins now, and each later Paddock sign-in adds
    newcomers. Setting it to null stops adding people; nobody is removed."""
    chat = db.get(Chat, chat_id)
    if chat is None or chat.kind != "group":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Group not found")
    chat.paddock_audience = body.paddock_audience
    added = channels.fill_paddock_group(db, chat)
    db.commit()
    if added:
        publish(added, {"type": "resync"})  # their apps fetch the chat list again and show the group
    return _group_outs(db, [chat])[0]


class BroadcastIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/broadcast", status_code=status.HTTP_201_CREATED)
def broadcast(
    body: BroadcastIn, me: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Post in Announcements AND push to everyone, even people with the app open.

    (A normal announcement only pushes to people whose app is closed.)
    """
    text = body.text.strip()
    if not text:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Write a message")
    chat = channels.announcements(db)
    message = Message(chat_id=chat.id, sender_id=me.id, text=text)
    db.add(message)
    db.commit()
    broadcast_message(db, message)  # live delivery + push to those offline
    members = member_ids(db, chat.id)
    online = [u for u in members if u != me.id and manager.is_online(u)]
    send_push(online, notification_for(db, message))
    return {"message_id": message.id, "recipients": len(members) - 1}


# ---------- Stats ----------

@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    today_start = datetime.now(EVENT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    local_day = func.date(func.timezone("Asia/Amman", Message.created_at))
    per_day = db.execute(
        select(local_day, func.count())
        .where(Message.kind != "system", Message.created_at >= today_start - timedelta(days=13))
        .group_by(local_day)
        .order_by(local_day)
    ).all()
    by_team = db.execute(
        select(Team.name, Team.tier, func.count(User.id))
        .outerjoin(User, User.team_id == Team.id)
        .group_by(Team.id)
        .order_by(Team.number)
    ).all()
    try:
        storage_bytes, storage_objects = storage.total_size()
    except Exception:  # storage down: show the rest of the stats anyway
        storage_bytes = storage_objects = None
    return {
        "users_total": db.scalar(select(func.count()).select_from(User)),
        "users_by_role": dict(db.execute(select(User.role, func.count()).group_by(User.role)).all()),
        "users_by_team": [{"team": n, "tier": t, "users": c} for n, t, c in by_team],
        "users_banned": db.scalar(select(func.count()).select_from(User).where(User.is_banned)),
        "push_enabled_users": db.scalar(select(func.count(distinct(PushSubscription.user_id)))),
        "active_today": db.scalar(
            select(func.count(distinct(Message.sender_id))).where(
                Message.kind != "system", Message.created_at >= today_start
            )
        ),
        "messages_per_day": [{"day": d.isoformat(), "messages": c} for d, c in per_day],
        "storage_bytes": storage_bytes,
        "storage_objects": storage_objects,
    }

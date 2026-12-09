from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Index, Integer, String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


ROLES = ("participant", "organizer", "admin")
TIERS = ("COCKPIT", "AUTONOMA")
ORGANIZER_CODE_KEY = "organizer_invite_code"  # app_settings key
FRIEND_CODE_KEY = "friend_invite_code"  # app_settings key: participant with no team
# direct = 1-to-1, group = normal group (admins create), announcements = the one channel
# everyone is in (organizers post), team = auto-created per team. The last two are
# managed by the system: members can't rename, add people or leave.
# support = Help Desk thread: one per team (or per user without a team) + all organizers (P10.5).
CHAT_KINDS = ("direct", "group", "announcements", "team", "radio", "support")
POSTING_ROLES = ("organizer", "admin")  # who may write in Announcements; Radio members
AUDIENCES = ("all", "COCKPIT", "AUTONOMA", "organizers")  # who sees a schedule event
# Who from JAGP Paddock joins a shared group automatically (chats.paddock_audience, set by admins)
PADDOCK_AUDIENCES = ("all", "organizers", "participants", "COCKPIT", "AUTONOMA")
# Full-text config for message search (Message.search_tsv, migration 0018, routers/search.py).
FTS_CONFIG = "english"


def trigram_index(name: str, column: str) -> Index:
    """GIN trigram index: makes ILIKE '%term%' an index lookup instead of a table scan."""
    return Index(name, column, postgresql_using="gin", postgresql_ops={column: "gin_trgm_ops"})


class Team(Base):
    """A JAGP team. Members sign up with the team's invite code."""

    __tablename__ = "teams"
    __table_args__ = (
        CheckConstraint(f"tier IN {TIERS}", name="ck_teams_tier"),
        trigram_index("ix_teams_name_trgm", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)  # team / car number
    tier: Mapped[str] = mapped_column(String(10))
    # Stored as plain text (normalized, no dash): the admin must be able to show/copy it again.
    invite_code: Mapped[str] = mapped_column(String(16), unique=True)
    # Team page (P10.8): editable by the team's members and admins.
    description: Mapped[str | None] = mapped_column(String(300))
    photo_key: Mapped[str | None] = mapped_column(String(255))
    car_photo_key: Mapped[str | None] = mapped_column(String(255))
    # Mirrored from JAGP Paddock (app/paddock_sync.py): Paddock's team ID (A-07, or the registration reference).
    paddock_id: Mapped[str | None] = mapped_column(String(20), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AppSetting(Base):
    """Small key/value settings, e.g. "organizer_invite_code"."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"role IN {ROLES}", name="ck_users_role"),
        trigram_index("ix_users_username_trgm", "username"),
        trigram_index("ix_users_display_name_trgm", "display_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(12), default="participant", server_default="participant")
    # Organizers and admins have no team. SET NULL: deleting a team keeps its users.
    team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), index=True
    )
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Part of every login token. Bumping it (password reset) logs out all old sessions.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Signed in through JAGP Paddock at least once (POST /auth/paddock): joins the groups admins share with Paddock.
    from_paddock: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    # Profile. The UI shows display_name, falling back to username when it's empty.
    display_name: Mapped[str | None] = mapped_column(String(50))
    bio: Mapped[str | None] = mapped_column(String(140))
    avatar_key: Mapped[str | None] = mapped_column(String(255))  # object storage key
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EmailOtp(Base):
    """A 6-digit email code for sign-up or password reset. One active code per email+purpose."""

    __tablename__ = "email_otps"

    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(10), primary_key=True)  # "signup" | "reset"
    code_hash: Mapped[str] = mapped_column(String(64))  # HMAC-SHA256, never the code itself
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Chat(Base):
    """A conversation. 1-to-1 chats have exactly two members; all other kinds are groups."""

    __tablename__ = "chats"
    __table_args__ = (
        CheckConstraint(f"kind IN {CHAT_KINDS}", name="ck_chats_kind"),
        # At most one Announcements channel.
        Index(
            "uq_chats_announcements", "kind", unique=True,
            postgresql_where=text("kind = 'announcements'"),
        ),
        # At most one Radio channel (organizers' walkie-talkie).
        Index("uq_chats_radio", "kind", unique=True, postgresql_where=text("kind = 'radio'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    is_group: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    kind: Mapped[str] = mapped_column(String(15), default="direct", server_default="direct")
    # Team groups only: one chat per team. SET NULL: deleting a team keeps its history.
    team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), unique=True
    )
    name: Mapped[str | None] = mapped_column(String(50))  # groups only
    # Groups only: which people from JAGP Paddock join automatically (PADDOCK_AUDIENCES), or None. Set by admins.
    paddock_audience: Mapped[str | None] = mapped_column(String(15))
    # For 1-to-1 chats: "<smaller user id>:<bigger user id>". The unique constraint
    # guarantees one chat per pair, even if both people start it at the same moment.
    direct_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    # Help Desk threads (P10.5): whose thread it is (a team, or one user without a team).
    support_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), unique=True
    )
    support_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ChatMember(Base):
    """Who is in which chat (many-to-many between users and chats)."""

    __tablename__ = "chat_members"

    chat_id: Mapped[int] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Read receipts: "I've read everything up to this message id" (a high-water mark,
    # one number per member instead of one row per message). None = nothing read yet.
    last_read_message_id: Mapped[int | None] = mapped_column(Integer)


class Message(Base):
    __tablename__ = "messages"
    # Loading a chat's history = "messages in chat X with id below Y, newest first".
    __table_args__ = (
        Index("ix_messages_chat_id_id", "chat_id", "id"),  # history pages, last message, unread
        # Foreign keys: without these, deleting a user / a message scans the whole table.
        Index("ix_messages_sender_id", "sender_id"),
        Index("ix_messages_reply_to_id", "reply_to_id", postgresql_where=text("reply_to_id IS NOT NULL")),
        Index("ix_messages_created_at", "created_at"),  # admin stats: today / last 14 days
        # Message search: stemmed whole words, and partial words.
        Index("ix_messages_search_tsv", "search_tsv", postgresql_using="gin"),
        trigram_index("ix_messages_text_trgm", "text"),
        Index("ix_messages_pinned", "chat_id", postgresql_where=text("pinned_at IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # "text" = normal message; "system" = event like "Alice added Bob" (sender = who did it).
    kind: Mapped[str] = mapped_column(String(10), default="text", server_default="text")
    text: Mapped[str] = mapped_column(Text)
    # Reply: the message being quoted (same chat). SET NULL keeps the reply if it's removed.
    reply_to_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    forwarded: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Media (feature 12+): object storage key and image size, so the UI can reserve space.
    media_key: Mapped[str | None] = mapped_column(String(255))
    media_width: Mapped[int | None] = mapped_column(Integer)
    media_height: Mapped[int | None] = mapped_column(Integer)
    media_type: Mapped[str | None] = mapped_column(String(50))  # e.g. "audio/webm"
    media_duration_ms: Mapped[int | None] = mapped_column(Integer)  # voice notes, videos
    media_name: Mapped[str | None] = mapped_column(String(255))  # files: original file name
    media_size: Mapped[int | None] = mapped_column(Integer)  # videos, files: bytes
    thumb_key: Mapped[str | None] = mapped_column(String(255))  # videos: first-frame JPEG
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Soft delete: the row stays (ids, order, replies keep working) but the content is wiped.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Pinned on top of the chat (P10.6, max 3 per chat).
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pinned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Full-text form of `text`, kept up to date by Postgres (generated column, migration 0018).
    # deferred: never loaded with the message, only used in WHERE by app/routers/search.py.
    search_tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed(f"to_tsvector('{FTS_CONFIG}', text)", persisted=True), deferred=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Reaction(Base):
    """One emoji per person per message (the primary key enforces it)."""

    __tablename__ = "reactions"

    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True  # user delete
    )
    emoji: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PushSubscription(Base):
    """A browser/device that agreed to receive push notifications for a user."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)  # push service URL for this device
    p256dh: Mapped[str] = mapped_column(String(200))  # browser's public key (payload encryption)
    auth: Mapped[str] = mapped_column(String(100))  # browser's auth secret
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Event(Base):
    """A schedule item (admin-editable). `audience` decides who sees it."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(f"audience IN {AUDIENCES}", name="ck_events_audience"),
        CheckConstraint("ends_at IS NULL OR ends_at > starts_at", name="ck_events_times"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(100))
    audience: Mapped[str] = mapped_column(String(12), default="all", server_default="all")
    # Push reminder 15 min before (P5.3) was sent. Reset when the start time changes.
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Set = mirrored from JAGP Paddock (app/paddock_sync.py), read-only here.
    paddock_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


FLAGS = ("GREEN", "YELLOW", "RED", "CHEQUERED")


class TrackFlag(Base):
    """Track status history (P10.2). The newest row is the current flag; none = GREEN."""

    __tablename__ = "track_flags"
    __table_args__ = (CheckConstraint(f"flag IN {FLAGS}", name="ck_track_flags_flag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    flag: Mapped[str] = mapped_column(String(10))
    message: Mapped[str | None] = mapped_column(String(140))
    # SET NULL: the history stays if the organizer's account is deleted.
    set_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


SLOT_STATUSES = ("waiting", "called", "on_track", "done", "skipped")
RESULT_STATUSES = ("DNF", "DSQ", "DNS")


class RaceSession(Base):
    """A race session ("Practice 1", "Final") for one tier (P10.3). Its entries are the run order."""

    __tablename__ = "race_sessions"
    __table_args__ = (CheckConstraint(f"tier IN {TIERS}", name="ck_race_sessions_tier"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    tier: Mapped[str] = mapped_column(String(10))
    # Leaderboard (P10.4): None = draft (organizers only). results_pushed: the one push was sent.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    results_pushed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Set = mirrored from JAGP Paddock (app/paddock_sync.py): run order, slots and qualifying times, read-only here.
    paddock_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SessionEntry(Base):
    """One team's slot in a session: position in the run order, planned time, status."""

    __tablename__ = "session_entries"
    __table_args__ = (
        CheckConstraint(f"status IN {SLOT_STATUSES}", name="ck_session_entries_status"),
        CheckConstraint(f"result_status IN {RESULT_STATUSES}", name="ck_session_entries_result"),
        Index("uq_session_entries_team", "session_id", "team_id", unique=True),
        Index("ix_session_entries_team_id", "team_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("race_sessions.id", ondelete="CASCADE"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    planned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(10), default="waiting", server_default="waiting")
    # The automatic "you're up in 10 min" was sent (reset when the slot is moved later).
    auto_called: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_status: Mapped[str | None] = mapped_column(String(3))  # DNF / DSQ / DNS (P10.4)


class LapTime(Base):
    """One lap time of a team in a session (P10.4). Best lap = MIN(ms)."""

    __tablename__ = "lap_times"
    __table_args__ = (CheckConstraint("ms > 0", name="ck_lap_times_ms"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("session_entries.id", ondelete="CASCADE"), index=True
    )
    ms: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Poll(Base):
    """A poll (P10.7). The question is the text of its message (kind "poll")."""

    __tablename__ = "polls"

    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    multiple: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    anonymous: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PollOption(Base):
    __tablename__ = "poll_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("polls.message_id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String(100))


class PollVote(Base):
    """One row per chosen option per voter. Changing a vote replaces the voter's rows."""

    __tablename__ = "poll_votes"

    option_id: Mapped[int] = mapped_column(ForeignKey("poll_options.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    # Denormalized: "my votes in this poll" without joining options.
    message_id: Mapped[int] = mapped_column(ForeignKey("polls.message_id", ondelete="CASCADE"), index=True)

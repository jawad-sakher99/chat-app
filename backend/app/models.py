from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))

    # Profile. The UI shows display_name, falling back to username when it's empty.
    display_name: Mapped[str | None] = mapped_column(String(50))
    bio: Mapped[str | None] = mapped_column(String(140))
    avatar_key: Mapped[str | None] = mapped_column(String(255))  # object storage key
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Chat(Base):
    """A conversation. 1-to-1 chats have exactly two members; groups come in feature 5."""

    __tablename__ = "chats"

    id: Mapped[int] = mapped_column(primary_key=True)
    is_group: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    name: Mapped[str | None] = mapped_column(String(50))  # groups only
    # For 1-to-1 chats: "<smaller user id>:<bigger user id>". The unique constraint
    # guarantees one chat per pair, even if both people start it at the same moment.
    direct_key: Mapped[str | None] = mapped_column(String(40), unique=True)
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
    __table_args__ = (Index("ix_messages_chat_id_id", "chat_id", "id"),)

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
    media_duration_ms: Mapped[int | None] = mapped_column(Integer)  # voice notes
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Soft delete: the row stays (ids, order, replies keep working) but the content is wiped.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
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

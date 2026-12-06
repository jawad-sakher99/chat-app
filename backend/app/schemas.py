from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def _lower(v):
    return v.strip().lower() if isinstance(v, str) else v


def _check_password(v: str) -> str:
    # bcrypt only uses the first 72 bytes and bcrypt>=5 rejects longer input.
    if len(v.encode("utf-8")) > 72:
        raise ValueError("Password is too long (max 72 bytes)")
    return v


class SignupStart(BaseModel):
    """Step 1: invite code + email -> we email a 6-digit code."""

    invite_code: str = Field(max_length=20)
    email: EmailStr
    _norm = field_validator("email", mode="before")(_lower)


class SignupVerify(SignupStart):
    """Step 2: the emailed code -> a short-lived signup token."""

    code: str = Field(max_length=10)


class SignupVerified(BaseModel):
    signup_token: str


class PaddockTicket(BaseModel):
    """A sign-in ticket from JAGP Paddock (routers/auth.py: paddock_login)."""

    ticket: str = Field(max_length=4000)


class SignupComplete(BaseModel):
    """Step 3: create the account."""

    signup_token: str
    # Lowercase letters, digits, underscore; used for "find users by username".
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_]+$")
    display_name: str | None = Field(default=None, max_length=50)
    password: str = Field(min_length=8)
    _norm = field_validator("username", mode="before")(_lower)
    _pw = field_validator("password")(_check_password)


class PasswordForgot(BaseModel):
    email: EmailStr
    _norm = field_validator("email", mode="before")(_lower)


class PasswordReset(PasswordForgot):
    code: str = Field(max_length=10)
    password: str = Field(min_length=8)
    _pw = field_validator("password")(_check_password)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class PublicUserOut(BaseModel):
    """What other users may see about someone (no email)."""

    id: int
    username: str
    display_name: str | None
    bio: str | None
    avatar_url: str | None  # short-lived presigned link, None if no avatar

    @classmethod
    def from_user(cls, user):
        from app.storage import presigned_url

        fields = {name: getattr(user, name) for name in cls.model_fields if hasattr(user, name)}
        fields["avatar_url"] = presigned_url(user.avatar_key) if user.avatar_key else None
        return cls(**fields)


class SearchUserOut(PublicUserOut):
    """People search result: public fields plus role and team, to tell people apart."""

    role: str
    team_name: str | None

    @classmethod
    def from_user(cls, user, team_name=None):
        public = PublicUserOut.from_user(user).model_dump()
        return cls(**public, role=user.role, team_name=team_name)


class UserOut(PublicUserOut):
    """The logged-in user's own profile: public fields plus email, role and team."""

    email: str
    role: str
    team_id: int | None


class ProfileUpdate(BaseModel):
    """PATCH body: only fields that are sent get changed. Empty string clears a field."""

    display_name: str | None = Field(default=None, max_length=50)
    bio: str | None = Field(default=None, max_length=140)

    @field_validator("display_name", "bio")
    @classmethod
    def blank_to_none(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())  # trim and collapse whitespace/newlines
        return v or None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---- Chats & messages ----

class ReplyPreview(BaseModel):
    """A short quote of the message being replied to."""

    id: int
    sender_id: int
    kind: str
    text: str  # shortened ("" if deleted)
    deleted: bool = False


# Allowed reactions (same set as the UI shows).
REACTION_EMOJIS = ("❤️", "😂", "👍", "😮", "😢", "🙏")


class ReactionGroup(BaseModel):
    emoji: str
    user_ids: list[int]  # who reacted with this emoji


class ReactionSet(BaseModel):
    emoji: str

    @field_validator("emoji")
    @classmethod
    def allowed(cls, v: str) -> str:
        if v not in REACTION_EMOJIS:
            raise ValueError(f"Reaction must be one of {' '.join(REACTION_EMOJIS)}")
        return v


class PollOptionOut(BaseModel):
    id: int
    text: str
    votes: int
    voter_ids: list[int]  # empty for anonymous polls


class PollOut(BaseModel):
    multiple: bool
    anonymous: bool
    closes_at: datetime | None
    closed: bool
    total_voters: int
    options: list[PollOptionOut]
    # The viewer's own choices. None in live broadcasts (same payload for everyone):
    # the app keeps the value it already has.
    my_votes: list[int] | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    chat_id: int
    sender_id: int
    kind: str  # "text" | "image" | "voice" | "video" | "file" | "system"
    text: str  # for images: the caption ("" if none)
    created_at: datetime
    forwarded: bool = False
    media_url: str | None = None  # short-lived presigned link (images, voice notes)
    media_width: int | None = None
    media_height: int | None = None
    media_type: str | None = None  # e.g. "audio/webm" (voice notes)
    media_duration_ms: int | None = None  # voice notes, videos
    media_name: str | None = None  # files: original name
    media_size: int | None = None  # videos, files: bytes
    thumb_url: str | None = None  # videos: poster image (presigned)
    download_url: str | None = None  # videos: same file, saved instead of played
    edited_at: datetime | None = None
    deleted_at: datetime | None = None  # set = "This message was deleted"
    pinned_at: datetime | None = None  # pinned on top of the chat (P10.6)
    reply_to: ReplyPreview | None = None  # filled in by messages_out()
    reactions: list[ReactionGroup] = []  # filled in by messages_out()
    poll: PollOut | None = None  # kind "poll": options and results (P10.7)


class MessageCreate(BaseModel):
    text: str = Field(max_length=4000)
    reply_to_id: int | None = None

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()  # keep inner newlines, drop leading/trailing whitespace
        if not v:
            raise ValueError("Message can't be empty")
        return v


class UploadStart(BaseModel):
    """Ask for a direct-upload link (video or file)."""

    kind: str = Field(pattern="^(video|file)$")
    name: str = Field(min_length=1, max_length=200)
    size: int = Field(ge=1)
    thumb_size: int | None = Field(default=None, ge=1)  # videos: first-frame JPEG


class UploadLink(BaseModel):
    url: str
    headers: dict[str, str]  # send exactly these with the PUT


class UploadTicket(BaseModel):
    key: str
    upload: UploadLink
    thumb: UploadLink | None = None


class MediaCreate(BaseModel):
    """Create the message once the browser's upload finished."""

    key: str = Field(max_length=255)
    name: str = Field(min_length=1, max_length=200)
    caption: str = Field(default="", max_length=1000)
    has_thumb: bool = False
    duration_ms: int | None = Field(default=None, ge=1)
    width: int | None = Field(default=None, ge=1, le=10000)
    height: int | None = Field(default=None, ge=1, le=10000)
    reply_to_id: int | None = None


class PollCreate(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    options: list[str] = Field(min_length=2, max_length=10)
    multiple: bool = False
    anonymous: bool = False
    closes_at: datetime | None = None

    @field_validator("question")
    @classmethod
    def clean_question(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a question")
        return v

    @field_validator("options")
    @classmethod
    def clean_options(cls, v: list[str]) -> list[str]:
        v = [" ".join(o.split()) for o in v]
        v = [o for o in v if o]
        if len(v) < 2:
            raise ValueError("Give at least 2 options")
        if any(len(o) > 100 for o in v):
            raise ValueError("Options are max 100 characters")
        if len({o.lower() for o in v}) != len(v):
            raise ValueError("Options must be different")
        return v

    @field_validator("closes_at")
    @classmethod
    def aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("Times need a timezone (ISO 8601 with an offset)")
        return v


class PollVoteIn(BaseModel):
    option_ids: list[int] = Field(max_length=10)  # empty = take my vote back


class MessageEdit(BaseModel):
    text: str = Field(max_length=4000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Message can't be empty")
        return v


class ForwardRequest(BaseModel):
    chat_ids: list[int] = Field(min_length=1, max_length=10)


class DirectChatCreate(BaseModel):
    user_id: int


def _clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ValueError("Name can't be empty")
    return v


class GroupCreate(BaseModel):
    name: str = Field(max_length=50)
    member_ids: list[int] = Field(min_length=1, max_length=50)  # people to add besides me

    _name = field_validator("name")(_clean_name)


class GroupRename(BaseModel):
    name: str = Field(max_length=50)

    _name = field_validator("name")(_clean_name)


class MembersAdd(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=50)


class ReadState(BaseModel):
    user_id: int
    last_read_message_id: int | None  # read everything up to this id


class MarkRead(BaseModel):
    message_id: int


class ChatOut(BaseModel):
    id: int
    is_group: bool
    kind: str  # direct | group | announcements | team | radio | support
    team_id: int | None = None  # team groups: the team (link to its team page)
    name: str | None  # groups only
    other_user: PublicUserOut | None  # 1-to-1 chats: the person you're talking to
    members: list[PublicUserOut]  # everyone in the chat, including me
    last_message: MessageOut | None
    unread_count: int  # messages from others I haven't read yet
    read_state: list[ReadState]  # each member's read position (for ✓✓ ticks)
    pinned: list[MessageOut] = []  # max 3, oldest pin first; only filled by GET /chats/{id}


class MessageHit(BaseModel):
    """One message search result (text only: the UI highlights the matching words)."""

    id: int
    chat_id: int
    sender_id: int
    sender_name: str
    kind: str
    text: str
    created_at: datetime


class MessageSearchOut(BaseModel):
    results: list[MessageHit]
    next_offset: int | None  # pass back as ?offset= for the next 20; None = no more

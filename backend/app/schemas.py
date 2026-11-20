from pydantic import BaseModel, EmailStr, Field, field_validator


class SignupRequest(BaseModel):
    email: EmailStr
    # Lowercase letters, digits, underscore; used later for "find users by username".
    username: str = Field(min_length=3, max_length=30, pattern=r"^[a-z0-9_]+$")
    password: str = Field(min_length=8)

    @field_validator("email", "username", mode="before")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("password")
    @classmethod
    def bcrypt_limit(cls, v: str) -> str:
        # bcrypt only uses the first 72 bytes and bcrypt>=5 rejects longer input.
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password is too long (max 72 bytes)")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def normalize(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class UserOut(BaseModel):
    id: int
    email: str
    username: str
    display_name: str | None
    bio: str | None
    avatar_url: str | None  # short-lived presigned link, None if no avatar

    @classmethod
    def from_user(cls, user) -> "UserOut":
        from app.storage import presigned_url

        return cls(
            id=user.id,
            email=user.email,
            username=user.username,
            display_name=user.display_name,
            bio=user.bio,
            avatar_url=presigned_url(user.avatar_key) if user.avatar_key else None,
        )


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

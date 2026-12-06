import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:  # e.g. password longer than 72 bytes
        return False


# No 0/O or 1/I/L: codes are read aloud and typed from screenshots.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_invite_code() -> str:
    """8 random characters (31^8 ≈ 8.5e11 possibilities), stored without the dash."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))


def normalize_invite_code(code: str) -> str:
    """What the user typed -> stored form: "abcd-efgh " -> "ABCDEFGH"."""
    return "".join(c for c in code.upper() if c.isalnum())


def _encode(payload: dict, minutes: int) -> str:
    payload["exp"] = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def _decode(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None


def create_access_token(user) -> str:
    # "ver" = user.token_version: a password reset bumps it, so older tokens stop working.
    payload = {"sub": str(user.id), "ver": user.token_version, "typ": "access"}
    return _encode(payload, settings.access_token_expire_minutes)


def decode_access_token(token: str) -> tuple[int, int] | None:
    """(user id, token version) of a valid login token, or None if invalid/expired."""
    p = _decode(token)
    # Tokens from before roles had no typ/ver: treat them as version 0 login tokens.
    if p is None or p.get("typ", "access") != "access":
        return None
    try:
        return int(p["sub"]), int(p.get("ver", 0))
    except (KeyError, ValueError):
        return None


# Used Paddock ticket ids (jti -> exp), kept until the ticket expires.
# shortcut: lives in this one process (like ratelimit.py and realtime.py) and is forgotten on restart; with several
# API servers, move it to a database table or Redis.
_used_jti: dict[str, int] = {}
_jti_lock = threading.Lock()


def decode_paddock_ticket(ticket: str) -> dict | None:
    """Claims of a ticket signed by JAGP Paddock's "diwan" function, or None. A valid ticket is used up here.

    HS256 with the shared PADDOCK_SSO_SECRET, issuer "paddock", audience "diwan", at most 300 s of life (exp - iat),
    iat not in the future (30 s skew), email_verified true, and a jti that was not used before (single-use).
    """
    if not settings.paddock_sso_secret:
        return None
    try:
        p = jwt.decode(ticket, settings.paddock_sso_secret, algorithms=["HS256"], audience="diwan",
                       issuer="paddock", options={"require": ["exp", "iat", "sub", "jti"], "verify_iat": False})  # iat checked below, with skew
    except jwt.PyJWTError:
        return None
    if p.get("typ") != "paddock" or p.get("role") not in ("organizer", "participant"):
        return None
    if p.get("email_verified") is not True or not isinstance(p["jti"], str) or not p["jti"]:
        return None
    now = int(time.time())
    # at most 5 minutes of life, and not signed in the future (30 s for clock differences)
    if not isinstance(p["iat"], (int, float)) or p["exp"] - p["iat"] > 300 or p["iat"] > now + 30:
        return None
    with _jti_lock:
        for j in [j for j, exp in _used_jti.items() if exp < now]:
            del _used_jti[j]
        if p["jti"] in _used_jti:
            return None
        _used_jti[p["jti"]] = int(p["exp"])
    return p


SIGNUP_TOKEN_MINUTES = 30


def create_signup_token(email: str, role: str, team_id: int | None) -> str:
    """Proof that this email was verified with an OTP for this invite (role/team)."""
    payload = {"sub": email, "role": role, "team_id": team_id, "typ": "signup"}
    return _encode(payload, SIGNUP_TOKEN_MINUTES)


def decode_signup_token(token: str) -> dict | None:
    p = _decode(token)
    return p if p is not None and p.get("typ") == "signup" else None

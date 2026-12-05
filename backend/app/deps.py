from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Reads 'Authorization: Bearer <jwt>' and returns the logged-in user, or 401."""
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    user = user_for_token(db, creds.credentials)
    if user is None:
        raise unauthorized
    return user


def user_for_token(db: Session, token: str) -> User | None:
    """The user of a valid login token; None if invalid, expired, outdated or banned.

    Checked on every request and WebSocket connect, so a ban works immediately.
    """
    decoded = decode_access_token(token)
    if decoded is None:
        return None
    user = db.get(User, decoded[0])
    if user is None or user.is_banned or user.token_version != decoded[1]:
        return None
    return user


def require_role(*roles: str):
    """Dependency: the logged-in user must have one of these roles (403 otherwise).

    Usage: `me: User = Depends(require_role("admin"))`. Enforced on the server, so hiding
    a button in the UI is never the only protection.
    """

    def check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed")
        return user

    return check

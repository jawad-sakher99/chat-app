"""6-digit email codes (OTP) for sign-up and password reset.

- Stored as an HMAC (keyed with the server secret), so a leaked database can't be
  brute-forced offline: 10^6 codes is nothing for a plain hash.
- Valid for 10 minutes, at most 5 wrong tries, then a new code is needed.
- One active code per email + purpose: asking again replaces the old one.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.models import EmailOtp

TTL = timedelta(minutes=10)
MAX_TRIES = 5


def _hash(email: str, purpose: str, code: str) -> str:
    msg = f"{purpose}:{email}:{code}".encode()
    return hmac.new(settings.jwt_secret.encode(), msg, hashlib.sha256).hexdigest()


def issue(db: Session, email: str, purpose: str) -> str:
    """Create (or replace) the code for this email and return it, to be emailed."""
    code = f"{secrets.randbelow(10**6):06d}"
    row = db.get(EmailOtp, (email, purpose)) or EmailOtp(email=email, purpose=purpose)
    row.code_hash = _hash(email, purpose, code)
    row.attempts = 0
    row.expires_at = datetime.now(timezone.utc) + TTL
    db.add(row)
    db.commit()
    return code


def verify(db: Session, email: str, purpose: str, code: str) -> None:
    """Use up the code, or raise 400 with a message the user can act on."""
    # Row lock: parallel wrong guesses must queue up, or they'd all read attempts=0
    # and the 5-try limit would not hold.
    row = db.get(EmailOtp, (email, purpose), with_for_update=True)
    if row is None or row.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Ask for a new one.")
    if not hmac.compare_digest(row.code_hash, _hash(email, purpose, code.strip())):
        row.attempts += 1
        left = MAX_TRIES - row.attempts
        if left <= 0:
            db.delete(row)
        db.commit()
        if left <= 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Too many wrong tries. Ask for a new code.")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Wrong code. {left} tries left.")
    db.delete(row)  # one use only
    db.commit()

"""Sign-up (invite code + email OTP), login and password reset.

Sign-up has three steps, so the account is only created for a verified email:
  1. POST /auth/signup/start  {invite_code, email}        -> 6-digit code by email
  2. POST /auth/signup/verify {invite_code, email, code}  -> signup_token (30 min)
  3. POST /auth/signup        {signup_token, username, display_name, password} -> logged in
The invite code decides the role: a team's code -> participant in that team,
the organizer code -> organizer.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import channels, otp, ratelimit
from app.database import get_db
from app.deps import get_current_user
from app.mailer import EmailError, send_email
from app.models import FRIEND_CODE_KEY, ORGANIZER_CODE_KEY, AppSetting, Team, User
from app.schemas import (
    LoginRequest,
    PaddockTicket,
    PasswordForgot,
    PasswordReset,
    SignupComplete,
    SignupStart,
    SignupVerified,
    SignupVerify,
    TokenResponse,
    UserOut,
)
from app.security import (
    create_access_token,
    create_signup_token,
    decode_paddock_ticket,
    decode_signup_token,
    hash_password,
    new_invite_code,
    normalize_invite_code,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

TEN_MIN = 600
BANNED = "This account has been banned. Contact the organizers."


def _logged_in(user: User) -> TokenResponse:
    return TokenResponse(access_token=create_access_token(user), user=UserOut.from_user(user))


def _resolve_invite(db: Session, code: str) -> tuple[str, int | None]:
    """(role, team_id) for an invite code, or 400."""
    code = normalize_invite_code(code)
    if code:
        team = db.scalar(select(Team).where(Team.invite_code == code))
        if team:
            return "participant", team.id
        org = db.get(AppSetting, ORGANIZER_CODE_KEY)
        if org and org.value == code:
            return "organizer", None
        friend = db.get(AppSetting, FRIEND_CODE_KEY)
        if friend and friend.value == code:
            return "participant", None
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "This invite code is not valid.")


def _email_code(email: str, code: str, why: str) -> None:
    try:
        send_email(
            email,
            f"{code} is your JAGP Diwan code",
            f"Your code to {why}: {code}\n\nIt expires in 10 minutes. "
            "If you didn't ask for it, ignore this email.",
        )
    except EmailError:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "We couldn't send the email. Try again in a minute."
        )


@router.post("/signup/start", status_code=status.HTTP_202_ACCEPTED)
def signup_start(body: SignupStart, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "signup-start", 10, TEN_MIN)
    _resolve_invite(db, body.invite_code)
    # Clear error is fine here: only people with a valid invite code get this far.
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "This email already has an account. Log in.")
    ratelimit.limit(request, "otp-email", 3, TEN_MIN, who=body.email)
    _email_code(body.email, otp.issue(db, body.email, "signup"), "create your account")
    return {"detail": "Code sent"}


@router.post("/signup/verify", response_model=SignupVerified)
def signup_verify(body: SignupVerify, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "signup-verify", 20, TEN_MIN)
    ratelimit.limit(request, "verify-email", 10, TEN_MIN, who=body.email)
    role, team_id = _resolve_invite(db, body.invite_code)
    otp.verify(db, body.email, "signup", body.code)
    return SignupVerified(signup_token=create_signup_token(body.email, role, team_id))


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignupComplete, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "signup", 20, TEN_MIN)
    claims = decode_signup_token(body.signup_token)
    if claims is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sign-up expired. Start again.")
    team_id = claims.get("team_id")
    if team_id is not None and db.get(Team, team_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This team no longer exists.")
    if db.scalar(select(User.id).where(User.email == claims["sub"])):
        raise HTTPException(status.HTTP_409_CONFLICT, "This email already has an account. Log in.")
    if db.scalar(select(User.id).where(User.username == body.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username is taken")

    user = User(
        email=claims["sub"],
        username=body.username,
        display_name=" ".join((body.display_name or "").split()) or None,
        password_hash=hash_password(body.password),
        role=claims["role"],
        team_id=team_id,
    )
    db.add(user)
    try:
        channels.join_default_chats(db, user)
        db.commit()
    except IntegrityError:  # two signups raced for the same email/username
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email or username already taken")
    db.refresh(user)
    return _logged_in(user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "login", 10, 60)
    # Per email, only FAILED logins count, so nobody can lock you out by sending logins
    # with your address. The attempt is counted BEFORE the (slow) bcrypt check and given
    # back on success: checking first would let a burst of parallel guesses all slip through.
    fail_key = f"login-fail:{body.email}"
    ratelimit.limit(request, "login-fail", 10, TEN_MIN, who=body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    # Same error for "no such user" and "wrong password", so emails can't be probed.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    ratelimit.undo(fail_key)
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, BANNED)
    return _logged_in(user)


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED)
def password_forgot(body: PasswordForgot, request: Request, db: Session = Depends(get_db)):
    """Always the same answer, so this can't be used to find out who has an account."""
    ratelimit.limit(request, "forgot", 10, TEN_MIN)
    user = db.scalar(select(User).where(User.email == body.email))
    if user and not user.is_banned and ratelimit.hit(f"otp-email:{body.email}", 3, TEN_MIN):
        _email_code(body.email, otp.issue(db, body.email, "reset"), "reset your password")
    return {"detail": "If this email has an account, a code is on its way."}


@router.post("/password/reset", response_model=TokenResponse)
def password_reset(body: PasswordReset, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "reset", 20, TEN_MIN)
    ratelimit.limit(request, "reset-email", 10, TEN_MIN, who=body.email)
    otp.verify(db, body.email, "reset", body.code)
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None:  # deleted after the code was sent
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Code expired. Ask for a new one.")
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, BANNED)
    user.password_hash = hash_password(body.password)
    user.token_version += 1  # log out every other session
    db.commit()
    return _logged_in(user)


def _free_username(db: Session, email: str) -> str:
    """A username for a new account made from a Paddock sign-in: the email's first part, made unique."""
    base = re.sub(r"[^a-z0-9_]", "_", email.split("@")[0].lower()).strip("_")[:24] or "jagp"
    if len(base) < 3:
        base = f"{base}_jagp"
    name, n = base, 1
    while db.scalar(select(User.id).where(User.username == name)):
        n += 1
        name = f"{base}_{n}"
    return name


@router.post("/paddock", response_model=TokenResponse)
def paddock_login(body: PaddockTicket, request: Request, db: Session = Depends(get_db)):
    """Sign in with a ticket from JAGP Paddock: the person is already signed in there.

    Matched by email: an existing Diwan account is logged in with its team left as it is; if Paddock says the person
    is an organizer and the account is a participant, it becomes an organizer (Paddock decides who organises; a role
    is never lowered here). An admin account is refused (admins use their password).
    Otherwise an account is made with the role Paddock gives (organizer or participant) and, for a team member, the
    Diwan team with the same name, if there is one. The account has a random password; "Forgot password" sets one.
    """
    ratelimit.limit(request, "paddock", 30, 60)
    claims = decode_paddock_ticket(body.ticket)
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This Paddock sign-in has expired. Open Diwan from Paddock again.")
    email = str(claims["sub"]).strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        team_id = None
        team_name = (claims.get("team") or {}).get("name") if isinstance(claims.get("team"), dict) else None
        if claims["role"] == "participant" and team_name:
            team_id = db.scalar(select(Team.id).where(func.lower(Team.name) == team_name.strip().lower()))
        user = User(
            email=email,
            username=_free_username(db, email),
            display_name=" ".join(str(claims.get("name") or "").split())[:50] or None,
            password_hash=hash_password(new_invite_code() + new_invite_code()),
            role=claims["role"],
            team_id=team_id,
        )
        db.add(user)
        try:
            channels.join_default_chats(db, user)
            db.commit()
        except IntegrityError:  # the same person opened Diwan twice at once
            db.rollback()
            user = db.scalar(select(User).where(func.lower(User.email) == email))
            if user is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "Try again")
        db.refresh(user)
    if user.role == "admin":  # a Paddock account must never unlock Diwan's admin powers
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins sign in with their password")
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, BANNED)
    if claims["role"] == "organizer" and user.role == "participant":
        user.role = "organizer"
        channels.sync_role_chats(db, user)  # into the organizers' Radio + Help Desk threads
    user.from_paddock = True
    channels.sync_paddock_groups(db, user)  # the groups admins share with people from Paddock
    db.commit()
    db.refresh(user)
    return _logged_in(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.from_user(user)

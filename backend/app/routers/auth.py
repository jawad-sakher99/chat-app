"""Sign-up (invite code + email OTP), login and password reset.

Sign-up has three steps, so the account is only created for a verified email:
  1. POST /auth/signup/start  {invite_code, email}        -> 6-digit code by email
  2. POST /auth/signup/verify {invite_code, email, code}  -> signup_token (30 min)
  3. POST /auth/signup        {signup_token, username, display_name, password} -> logged in
The invite code decides the role: a team's code -> participant in that team,
the organizer code -> organizer.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import channels, otp, ratelimit
from app.database import get_db
from app.deps import get_current_user
from app.mailer import EmailError, send_email
from app.models import ORGANIZER_CODE_KEY, AppSetting, Team, User
from app.schemas import (
    LoginRequest,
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
    decode_signup_token,
    hash_password,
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


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.from_user(user)

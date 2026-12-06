"""Make a user admin (creating the account if needed) and print the organizer invite code.

Run from backend/:  .venv\\Scripts\\python scripts/make_admin.py you@example.com
On the host:        python scripts/make_admin.py you@example.com

Sign-up needs an invite code, so the very first admin is made with this script.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so `import app` works

from sqlalchemy import select  # noqa: E402

from app import channels  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import ORGANIZER_CODE_KEY, AppSetting, User  # noqa: E402
from app.security import hash_password, new_invite_code  # noqa: E402


def main(email: str) -> None:
    email = email.strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            username = input("New account. Username (a-z, 0-9, _): ").strip().lower()
            password = getpass.getpass("Password (min 8): ")
            if len(password) < 8:
                sys.exit("Password too short.")
            user = User(email=email, username=username, password_hash=hash_password(password))
            db.add(user)
            channels.join_default_chats(db, user)
        user.role, user.team_id = "admin", None
        channels.sync_role_chats(db, user)

        code = db.get(AppSetting, ORGANIZER_CODE_KEY)
        if code is None:
            code = AppSetting(key=ORGANIZER_CODE_KEY, value=new_invite_code())
            db.add(code)
        db.commit()
        print(f"{user.email} (@{user.username}) is now admin.")
        print(f"Organizer invite code: {code.value[:4]}-{code.value[4:]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

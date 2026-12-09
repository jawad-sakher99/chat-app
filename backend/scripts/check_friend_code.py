"""Checks for the friends invite code (participant, no team), on a LOCAL database only.
   From backend/:  PYTHONPATH=. .venv/Scripts/python scripts/check_friend_code.py"""
import uuid
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import FRIEND_CODE_KEY, ORGANIZER_CODE_KEY, AppSetting, Team, User
from app.routers import admin as admin_router
from app.routers.auth import _resolve_invite
from app.security import create_access_token

db = SessionLocal()
admin = User(email=f"fc-admin-{uuid.uuid4().hex[:6]}@example.com", username=f"fcadm_{uuid.uuid4().hex[:8]}", password_hash="x", role="admin")
db.add(admin); db.commit()
c = TestClient(app)
h = {"Authorization": f"Bearer {create_access_token(admin)}"}
ok = []
try:
    f1 = c.get("/admin/friend-code", headers=h).json()["invite_code"]
    ok.append(("GET creates and keeps the code", c.get("/admin/friend-code", headers=h).json()["invite_code"] == f1, f1))
    f2 = c.post("/admin/friend-code", headers=h).json()["invite_code"]
    ok.append(("POST makes a new code", f2 != f1 and db.get(AppSetting, FRIEND_CODE_KEY).value == f2, (f1, f2)))
    org = c.get("/admin/organizer-code", headers=h).json()["invite_code"]
    ok.append(("organizer code still works", _resolve_invite(db, org) == ("organizer", None), org))
    ok.append(("friend code -> participant, no team", _resolve_invite(db, f2[:4].lower() + "-" + f2[4:]) == ("participant", None), f2))
    try:
        _resolve_invite(db, f1); ok.append(("old friend code refused", False, f1))
    except HTTPException as e:
        ok.append(("old friend code refused", e.status_code == 400, e.status_code))
    team = db.query(Team).first()
    if team:
        ok.append(("team code still works", _resolve_invite(db, team.invite_code) == ("participant", team.id), team.invite_code))
    # Force collisions: the generator must skip codes already used by a team, organizer or friend code.
    taken = [team.invite_code if team else org, org, f2]
    seq = iter(taken + ["FRESH234"])
    real = admin_router.new_invite_code
    admin_router.new_invite_code = lambda: next(seq)
    try:
        ok.append(("unique_code skips team/organizer/friend codes", admin_router._unique_code(db) == "FRESH234", taken))
    finally:
        admin_router.new_invite_code = real
    u = User(email=f"fc-user-{uuid.uuid4().hex[:6]}@example.com", username=f"fcusr_{uuid.uuid4().hex[:8]}", password_hash="x", role="participant")
    db.add(u); db.commit()
    ok.append(("non-admin gets 403", c.get("/admin/friend-code", headers={"Authorization": f"Bearer {create_access_token(u)}"}).status_code == 403, ""))
    db.delete(u); db.commit()
finally:
    db.delete(admin); db.commit()
for n, good, info in ok: print("PASS" if good else "FAIL", n, "" if good else info)
print(sum(g for _, g, _ in ok), "of", len(ok), "passed")

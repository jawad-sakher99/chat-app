"""Checks for POST /auth/paddock (sign in from JAGP Paddock), on a LOCAL database only (it adds a team and users).
   From backend/, with PADDOCK_SSO_SECRET set in .env:  PYTHONPATH=. .venv/bin/python scripts/check_paddock_login.py"""
import time, uuid
import jwt
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import Chat, ChatMember, Team, User
from app.config import settings
from app.security import hash_password

S = settings.paddock_sso_secret
def ticket(**kw):
    now = int(time.time())
    c = {"iss": "paddock", "aud": "diwan", "typ": "paddock", "iat": now, "exp": now + 120, "sub": "rana@example.org",
         "name": "Rana Hijazi", "role": "participant", "team": {"name": "Falcon Dynamics", "tier": "AUTONOMA"}, "jti": str(uuid.uuid4()), "email_verified": True}
    c.update(kw); secret = c.pop("_secret", S)
    c = {k: v for k, v in c.items() if v is not None}  # None = leave the claim out
    return jwt.encode(c, secret, algorithm="HS256")

db = SessionLocal()
if not db.query(Team).filter_by(name="Falcon Dynamics").first():
    db.add(Team(name="Falcon Dynamics", number=7, tier="AUTONOMA", invite_code="FALCON07")); db.commit()
team = db.query(Team).filter_by(name="Falcon Dynamics").one()
c = TestClient(app)
ok = []
r = c.post("/auth/paddock", json={"ticket": ticket()}); ok.append(("new participant", r.status_code == 200, r.text[:200]))
u = db.query(User).filter_by(email="rana@example.org").one(); db.refresh(u)
ok.append(("joined team", u.team_id == team.id and u.role == "participant", (u.team_id, u.role, u.username)))
tok = r.json()["access_token"]; me = c.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
ok.append(("token works", me.status_code == 200, me.text[:100]))
r2 = c.post("/auth/paddock", json={"ticket": ticket(name="Other")})
db.refresh(u); ok.append(("existing account kept", r2.status_code == 200 and u.role == "participant" and u.display_name != "Other" and db.query(User).filter_by(email="rana@example.org").count() == 1, r2.text[:100]))
r2 = c.post("/auth/paddock", json={"ticket": ticket(name="Other", role="organizer")})
db.refresh(u); ok.append(("Paddock organizer promotes a participant", r2.status_code == 200 and u.role == "organizer" and u.team_id == team.id and r2.json()["user"]["role"] == "organizer", r2.text[:100]))
r2 = c.post("/auth/paddock", json={"ticket": ticket(name="Other")})
db.refresh(u); ok.append(("never lowered", r2.status_code == 200 and u.role == "organizer", r2.text[:100]))
r = c.post("/auth/paddock", json={"ticket": ticket(sub="Org.Person@Example.org", role="organizer", team=None)})
ok.append(("new organizer", r.status_code == 200 and r.json()["user"]["role"] == "organizer", r.text[:200]))
for name, kw in [("wrong secret", {"_secret": "nope-nope-nope-nope-nope-nope-nope"}), ("expired", {"exp": int(time.time()) - 10}),
                 ("wrong audience", {"aud": "x"}), ("wrong issuer", {"iss": "x"}), ("admin role refused", {"role": "admin", "sub": "x@example.org"}),
                 ("wrong typ", {"typ": "access"})]:
    r = c.post("/auth/paddock", json={"ticket": ticket(**kw)}); ok.append((name, r.status_code == 401, r.status_code))
r = c.post("/auth/paddock", json={"ticket": jwt.encode({"sub": "1", "ver": 0, "typ": "access", "exp": int(time.time()) + 60}, settings.jwt_secret, algorithm="HS256")})
ok.append(("Diwan login token is not a ticket", r.status_code == 401, r.status_code))
for name, kw in [("email_verified missing", {"email_verified": None}), ("email_verified false", {"email_verified": False}),
                 ("email_verified as string refused", {"email_verified": "true"}), ("jti missing", {"jti": None}), ("jti empty", {"jti": ""})]:
    r = c.post("/auth/paddock", json={"ticket": ticket(**kw)}); ok.append((name, r.status_code == 401, r.status_code))
now = int(time.time())
for name, kw, want in [("lifetime over 300 s refused", {"iat": now, "exp": now + 301}, 401), ("lifetime 300 s ok", {"iat": now, "exp": now + 300}, 200),
                       ("iat 60 s in future refused", {"iat": now + 60, "exp": now + 120}, 401), ("iat 20 s in future ok (skew)", {"iat": now + 20, "exp": now + 120}, 200)]:
    r = c.post("/auth/paddock", json={"ticket": ticket(**kw)}); ok.append((name, r.status_code == want, r.status_code))
t = ticket(); r1 = c.post("/auth/paddock", json={"ticket": t}); r2 = c.post("/auth/paddock", json={"ticket": t})
ok.append(("ticket is single-use", r1.status_code == 200 and r2.status_code == 401, (r1.status_code, r2.status_code)))
u.password_hash = hash_password("pw-check-123"); db.commit()  # PR #3 broke this: login() used Paddock's `claims`
r = c.post("/auth/login", json={"email": "rana@example.org", "password": "pw-check-123"})
ok.append(("password login still works", r.status_code == 200 and r.json()["user"]["role"] == "organizer", (r.status_code, r.text[:100])))
admin = User(email="paddock-admin@example.org", username=f"padm_{uuid.uuid4().hex[:8]}", password_hash="x", role="admin")
db.add(admin); db.commit()
try:
    r = c.post("/auth/paddock", json={"ticket": ticket(sub="Paddock-Admin@example.org", role="organizer", team=None)})
    ok.append(("existing admin refused", r.status_code == 403 and "password" in r.text, (r.status_code, r.text[:100])))
finally:
    db.delete(admin); db.commit()
# Shared groups for people from Paddock (admins pick who joins: all / organizers / participants / a tier)
db.refresh(u); ok.append(("Paddock sign-in marks the account", u.from_paddock is True, u.from_paddock))
boss = User(email=f"grp-admin-{uuid.uuid4().hex[:6]}@example.org", username=f"gadm_{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("pw-admin-123"), role="admin")
local = User(email=f"local-{uuid.uuid4().hex[:6]}@example.org", username=f"loc_{uuid.uuid4().hex[:8]}", password_hash="x", role="organizer")
db.add_all([boss, local]); db.commit()
ah = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": boss.email, "password": "pw-admin-123"}).json()["access_token"]}
g_org = Chat(is_group=True, kind="group", name="Org crew"); g_cock = Chat(is_group=True, kind="group", name="COCKPIT pits")
db.add_all([g_org, g_cock]); db.commit()
try:
    inside = lambda chat, user: db.get(ChatMember, (chat.id, user.id)) is not None
    r = c.put(f"/admin/groups/{g_org.id}/paddock", json={"paddock_audience": "organizers"}, headers=ah)
    db.expire_all()
    ok.append(("sharing adds Paddock organizers now", r.status_code == 200 and inside(g_org, u), (r.status_code, r.text[:120])))
    ok.append(("non-Paddock accounts not added", not inside(g_org, local), "local organizer was added"))
    r = c.put(f"/admin/groups/{g_cock.id}/paddock", json={"paddock_audience": "COCKPIT"}, headers=ah); db.expire_all()
    ok.append(("tier audience skips others", r.status_code == 200 and not inside(g_cock, u), r.status_code))
    r = c.put(f"/admin/groups/{g_org.id}/paddock", json={"paddock_audience": "everyone"}, headers=ah)
    ok.append(("bad audience refused", r.status_code == 422, r.status_code))
    db.delete(db.get(ChatMember, (g_org.id, u.id))); db.commit()  # they left; the next Paddock sign-in brings it back
    r = c.post("/auth/paddock", json={"ticket": ticket()}); db.expire_all()
    ok.append(("Paddock sign-in joins shared groups", r.status_code == 200 and inside(g_org, u), r.status_code))
    rr = c.get("/admin/groups", headers=ah)
    ok.append(("admin lists groups", rr.status_code == 200 and any(x["id"] == g_org.id and x["paddock_audience"] == "organizers" for x in rr.json()), rr.text[:120]))
    r = c.put(f"/admin/groups/{g_org.id}/paddock", json={"paddock_audience": None}, headers=ah); db.expire_all()
    ok.append(("unsharing removes nobody", r.status_code == 200 and inside(g_org, u), r.status_code))
    r = c.get("/admin/groups", headers={"Authorization": f"Bearer {r1.json()['access_token']}"})
    ok.append(("non-admin refused", r.status_code == 403, r.status_code))
finally:
    for x in (g_org, g_cock, boss, local): db.delete(db.merge(x))
    db.commit()
settings.paddock_sso_secret = ""
r = c.post("/auth/paddock", json={"ticket": ticket()}); ok.append(("off when no secret", r.status_code == 401, r.status_code))
for n, good, info in ok: print("PASS" if good else "FAIL", n, "" if good else info)
print(sum(g for _, g, _ in ok), "of", len(ok), "passed")

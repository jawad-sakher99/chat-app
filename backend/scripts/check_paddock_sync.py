"""Checks for app/paddock_sync.py (JAGP Paddock -> Diwan) on a LOCAL database only: it adds teams, events and sessions.
   From backend/:  PYTHONPATH=. .venv/bin/python scripts/check_paddock_sync.py
   Optional: a real feed saved as JSON to check its shape too:  ... check_paddock_sync.py feed.json"""
import copy
import json
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Chat, Event, LapTime, RaceSession, SessionEntry, Team, User
from app.paddock_sync import apply_feed
from app.security import create_access_token, hash_password

FEED = {
    "source": "paddock", "version": 1, "generated_at": "2027-04-04T05:00:00Z",
    "dates": {"day1": "2027-04-04", "day2": "2027-04-05"},
    "teams": [
        {"id": "ZZ-01", "ref": "TEST-R901", "name": "Sync Test Falcons", "name_ar": None, "tier": "AUTONOMA"},
        {"id": "ZZ-02", "ref": "TEST-R902", "name": "Sync Test Comets", "name_ar": None, "tier": "AUTONOMA"},
        {"id": "ZZ-03", "ref": "TEST-R903", "name": "Sync Test Drivers", "name_ar": None, "tier": "COCKPIT"},
    ],
    "schedule": [
        {"key": "zz-academy-0", "title": "C0 Sync test session", "title_ar": "", "starts_at": "2026-12-21T19:00:00+03:00",
         "ends_at": "2026-12-21T21:00:00+03:00", "location": "Online", "audience": "all"},
        {"key": "zz-raceday-a", "title": "AUTONOMA sync test briefing", "title_ar": "", "starts_at": "2027-04-04T08:10:00+03:00",
         "ends_at": None, "location": "Race venue", "audience": "AUTONOMA"},
    ],
    "race": {
        "AUTONOMA": {"layout": "L1", "run_order": [
            {"team_id": "ZZ-02", "position": 1, "planned_at": "2027-04-04T08:30:00+03:00", "step": None},
            {"team_id": "ZZ-01", "position": 2, "planned_at": "2027-04-04T08:36:30+03:00", "step": None}],
            "qualifying": [], "bracket": []},
        "COCKPIT": {"layout": "L2", "run_order": [
            {"team_id": "ZZ-03", "position": 1, "planned_at": "2027-04-04T12:50:00+03:00", "step": None}],
            "qualifying": [], "bracket": []},
    },
}

ok = []
db = SessionLocal()
# clean earlier runs
for t in db.scalars(select(Team).where(Team.paddock_id.like("ZZ-%"))):
    db.query(Chat).filter(Chat.team_id == t.id).delete()
    db.delete(t)
for e in db.scalars(select(Event).where(Event.paddock_key.like("zz-%"))):
    db.delete(e)
for s in db.scalars(select(RaceSession).where(RaceSession.paddock_key.is_not(None))):
    db.delete(s)
for t in db.scalars(select(Team).where(Team.name.like("Sync Test %") | Team.name.like("Dbg %"))):
    db.query(Chat).filter(Chat.team_id == t.id).delete()
    db.delete(t)
db.commit()
# a team made in Diwan before the link, with the same name: it gets linked, not duplicated
old = db.scalar(select(Team).where(Team.name == "Sync Test Comets"))
if old is None:
    from app.channels import create_team_chat
    old = Team(name="Sync Test Comets", number=9901, tier="AUTONOMA", invite_code="ZZCOMETS")
    db.add(old); db.flush(); create_team_chat(db, old)
db.commit()

changed = apply_feed(db, copy.deepcopy(FEED))
ok.append(("first sync changes teams, schedule and race", {"teams", "schedule", "race"} <= changed.keys(), changed))
teams = {t.paddock_id: t for t in db.scalars(select(Team).where(Team.paddock_id.like("ZZ-%")))}
ok.append(("3 teams, the existing one linked", len(teams) == 3 and teams["ZZ-02"].id == old.id, (list(teams), teams["ZZ-02"].id, old.id, old.name)))
ok.append(("new teams have a team group", all(db.scalar(select(Chat.id).where(Chat.kind == "team", Chat.team_id == t.id)) for t in teams.values()), ""))
ok.append(("second sync changes nothing", apply_feed(db, copy.deepcopy(FEED)) == {}, ""))
a = db.scalar(select(RaceSession).where(RaceSession.paddock_key == "quali-AUTONOMA"))
entries = list(db.scalars(select(SessionEntry).where(SessionEntry.session_id == a.id).order_by(SessionEntry.position)))
ok.append(("AUTONOMA run order", [e.team_id for e in entries] == [teams["ZZ-02"].id, teams["ZZ-01"].id], [e.team_id for e in entries]))
ok.append(("draft until qualifying times", a.published_at is None, a.published_at))

# Paddock changes: rename, new order, a guide step, qualifying times, an event moved and one dropped, a bracket
f2 = copy.deepcopy(FEED)
f2["teams"][0]["name"] = "Sync Test Falcons Renamed"
f2["race"]["AUTONOMA"]["run_order"] = [
    {"team_id": "ZZ-01", "position": 1, "planned_at": "2027-04-04T08:30:00+03:00", "step": 3},
    {"team_id": "ZZ-02", "position": 2, "planned_at": "2027-04-04T08:36:30+03:00", "step": None}]
f2["race"]["AUTONOMA"]["qualifying"] = [{"team_id": "ZZ-01", "seed": 1, "seconds": 41.27}, {"team_id": "ZZ-02", "seed": 2, "seconds": 44.5}]
f2["race"]["AUTONOMA"]["bracket"] = [{"name": "Round of 32", "layout": "L3", "matches": [
    {"key": "r0m0", "a": {"id": "ZZ-01", "seed": 1, "bye": False}, "b": {"id": None, "seed": 32, "bye": True}, "winner": "ZZ-01"}]}]
f2["schedule"][0]["starts_at"] = "2026-12-22T19:00:00+03:00"
f2["schedule"][0]["ends_at"] = "2026-12-22T21:00:00+03:00"
del f2["schedule"][1]
apply_feed(db, f2)
db.expire_all()
ok.append(("rename follows Paddock (team and its group)", db.get(Team, teams["ZZ-01"].id).name == "Sync Test Falcons Renamed"
           and db.scalar(select(Chat.name).where(Chat.kind == "team", Chat.team_id == teams["ZZ-01"].id)) == "Sync Test Falcons Renamed", ""))
entries = list(db.scalars(select(SessionEntry).where(SessionEntry.session_id == a.id).order_by(SessionEntry.position)))
ok.append(("new run order and the guide's step", [e.team_id for e in entries] == [teams["ZZ-01"].id, teams["ZZ-02"].id] and entries[0].status == "on_track", [(e.team_id, e.status) for e in entries]))
laps = {e.team_id: [lap.ms for lap in db.scalars(select(LapTime).where(LapTime.entry_id == e.id))] for e in entries}
ok.append(("qualifying times as laps", laps == {teams["ZZ-01"].id: [41270], teams["ZZ-02"].id: [44500]}, laps))
ok.append(("published once times are in", db.get(RaceSession, a.id).published_at is not None, ""))
ev = db.scalar(select(Event).where(Event.paddock_key == "zz-academy-0"))
ok.append(("event moved, reminder again", ev.starts_at.isoformat().startswith("2026-12-22") and ev.reminder_sent is False, ev.starts_at))
ok.append(("dropped event deleted", db.scalar(select(Event).where(Event.paddock_key == "zz-raceday-a")) is None, ""))

# API: read-only in Diwan, bracket readable
admin = db.scalar(select(User).where(User.email == "zz-sync-admin@example.org"))
if admin is None:
    admin = User(email="zz-sync-admin@example.org", username="zz_sync_admin", password_hash=hash_password("x" * 12), role="admin")
    db.add(admin); db.commit()
h = {"Authorization": f"Bearer {create_access_token(admin)}"}
c = TestClient(app)
r = c.get("/race/sessions", headers=h)
mine = [s for s in r.json() if s["id"] == a.id]
ok.append(("sessions say from_paddock", r.status_code == 200 and mine and mine[0]["from_paddock"] is True, r.status_code))
for name, call in [
    ("rename refused", lambda: c.patch(f"/race/sessions/{a.id}", json={"name": "x", "tier": "AUTONOMA"}, headers=h)),
    ("delete refused", lambda: c.delete(f"/race/sessions/{a.id}", headers=h)),
    ("delay refused", lambda: c.post(f"/race/sessions/{a.id}/delay", json={"minutes": 5}, headers=h)),
    ("status refused", lambda: c.post(f"/race/entries/{entries[1].id}/status", json={"status": "called"}, headers=h)),
    ("lap refused", lambda: c.post(f"/race/entries/{entries[1].id}/laps", json={"time": "40.1"}, headers=h)),
    ("event edit refused", lambda: c.delete(f"/schedule/{ev.id}", headers=h)),
    ("team rename refused", lambda: c.patch(f"/admin/teams/{teams['ZZ-03'].id}", json={"name": "Other"}, headers=h)),
    ("team delete refused", lambda: c.delete(f"/admin/teams/{teams['ZZ-03'].id}", headers=h)),
]:
    r = call(); ok.append((name, r.status_code == 409, (r.status_code, r.text[:120])))
r = c.get("/race/bracket", headers=h)
b = r.json()
ok.append(("bracket with Diwan teams", r.status_code == 200 and b["AUTONOMA"][0]["matches"][0]["winner"] == teams["ZZ-01"].id
           and b["AUTONOMA"][0]["matches"][0]["b"]["bye"] is True, r.text[:200]))
r = c.get("/schedule", headers=h)
ok.append(("schedule says from_paddock", any(e.get("from_paddock") for e in r.json()), ""))

if len(sys.argv) > 1:  # a real feed: it applies (on a test database!) and says nothing on a second run
    real = json.load(open(sys.argv[1]))
    first = apply_feed(db, copy.deepcopy(real))
    ok.append(("real feed applies", True, first))
    ok.append(("real feed: second run changes nothing", apply_feed(db, copy.deepcopy(real)) == {}, ""))

for n, good, info in ok:
    print("PASS" if good else "FAIL", n, "" if good else info)
print(sum(g for _, g, _ in ok), "of", len(ok), "passed")

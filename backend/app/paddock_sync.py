"""Mirror JAGP Paddock's competition data into Diwan (Paddock owns it, Diwan shows it).

Once a minute (app/reminders.py loop) the API fetches Paddock's read-only feed (settings.paddock_feed_url, Supabase
function "diwan-feed", with PADDOCK_SSO_SECRET as the bearer token) and applies it:

- Teams: matched by Paddock ID, else by name (then linked). New Paddock teams get a Diwan team, its team group and an
  invite code, with the next free number. Name and tier follow Paddock. A team that left Paddock stays in Diwan.
- Schedule: Academy sessions and race-day times become events (paddock_key set). Moved ones are moved (the
  15-minute reminder fires again), ones Paddock dropped are deleted.
- Race: one "Qualifying" session per tier (paddock_key "quali-<TIER>"): run order and Day-1 slot times (so the
  automatic call to grid works), the slot status from the Logistical Guide's step, and each qualifying time as the
  team's lap. Published once there is a qualifying time.
- Knockout bracket: kept as JSON in app_settings ("paddock_bracket") for GET /race/bracket.

Items from Paddock are read-only in Diwan's API (routers/race.py, schedule.py, admin.py answer 409).
Off when PADDOCK_SSO_SECRET is empty.
"""
import json
import logging
import secrets
from datetime import datetime

import requests
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import channels
from app.config import settings
from app.database import SessionLocal
from app.models import AUDIENCES, TIERS, AppSetting, Chat, Event, LapTime, RaceSession, SessionEntry, Team

log = logging.getLogger(__name__)
BRACKET_KEY = "paddock_bracket"
TIMEOUT = 15
# Paddock's guide steps (0 pit table, 1 pre-grid, 2 grid, 3 run, 4 post-run, 5 back at the pits) -> slot status
STEP_STATUS = {0: "waiting", 1: "called", 2: "called", 3: "on_track", 4: "done", 5: "done"}


def fetch_feed() -> dict | None:
    if not settings.paddock_sso_secret or not settings.paddock_feed_url:
        return None
    r = requests.get(settings.paddock_feed_url, timeout=TIMEOUT,
                     headers={"Authorization": f"Bearer {settings.paddock_sso_secret}"})
    r.raise_for_status()
    feed = r.json()
    if feed.get("source") != "paddock" or feed.get("version") != 1:
        raise ValueError("Not a Paddock feed (version 1)")
    return feed


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _free_number(db: Session) -> int:
    return (db.scalar(select(func.max(Team.number))) or 0) + 1


def sync_teams(db: Session, teams: list[dict]) -> tuple[dict[str, int], int]:
    """Paddock team ID -> Diwan team id. Returns the map and how many teams changed."""
    ids: dict[str, int] = {}
    changed = 0
    for t in teams:
        pid, name, tier = str(t["id"])[:20], " ".join(str(t["name"]).split())[:60], t["tier"]
        if tier not in TIERS or not name:
            continue
        team = db.scalar(select(Team).where(Team.paddock_id == pid))
        if team is None:  # made in Diwan before the link: same name
            team = db.scalar(select(Team).where(func.lower(Team.name) == name.lower(), Team.paddock_id.is_(None)))
            if team is not None:
                team.paddock_id = pid
                changed += 1
        if team is None:
            team = Team(name=name, number=_free_number(db), tier=tier, invite_code=_new_code(db), paddock_id=pid)
            db.add(team)
            db.flush()
            channels.create_team_chat(db, team)
            changed += 1
        if team.name != name and not db.scalar(select(Team.id).where(func.lower(Team.name) == name.lower(), Team.id != team.id)):
            team.name = name
            chat = db.scalar(select(Chat).where(Chat.kind == "team", Chat.team_id == team.id))
            if chat is not None:  # the team group follows the team's name
                chat.name = name
            changed += 1
        if team.tier != tier:
            team.tier = tier
            changed += 1
        ids[pid] = team.id
    return ids, changed


def _new_code(db: Session) -> str:
    from app.security import new_invite_code
    while True:
        code = new_invite_code()
        if not db.scalar(select(Team.id).where(Team.invite_code == code)):
            return code


def sync_schedule(db: Session, items: list[dict]) -> int:
    changed = 0
    keep = set()
    for it in items:
        key = str(it["key"])[:120]
        audience = it.get("audience", "all")
        if audience not in AUDIENCES:
            continue
        keep.add(key)
        starts, ends = _dt(it["starts_at"]), _dt(it.get("ends_at"))
        title, location = str(it["title"])[:100], (it.get("location") or None)
        ev = db.scalar(select(Event).where(Event.paddock_key == key))
        if ev is None:
            db.add(Event(paddock_key=key, title=title, starts_at=starts, ends_at=ends, location=location, audience=audience))
            changed += 1
            continue
        if (ev.title, ev.starts_at, ev.ends_at, ev.location, ev.audience) != (title, starts, ends, location, audience):
            if ev.starts_at != starts:
                ev.reminder_sent = False  # moved: remind again before the new time
            # all at once: the start and the end must never disagree, even for a moment (ck_events_times)
            ev.title, ev.starts_at, ev.ends_at, ev.location, ev.audience = title, starts, ends, location, audience
            changed += 1
    for ev in db.scalars(select(Event).where(Event.paddock_key.is_not(None))):
        if ev.paddock_key not in keep:
            db.delete(ev)
            changed += 1
    return changed


def sync_race(db: Session, race: dict, team_ids: dict[str, int]) -> int:
    changed = 0
    for tier in TIERS:
        data = race.get(tier) or {}
        key = f"quali-{tier}"
        session = db.scalar(select(RaceSession).where(RaceSession.paddock_key == key))
        name = f"Qualifying · {data.get('layout') or ''}".strip(" ·")
        if session is None:
            session = RaceSession(name=name, tier=tier, paddock_key=key)
            db.add(session)
            db.flush()
            changed += 1
        session.name = name
        existing = {e.team_id: e for e in db.scalars(select(SessionEntry).where(SessionEntry.session_id == session.id))}
        seen = set()
        for slot in data.get("run_order") or []:
            tid = team_ids.get(str(slot["team_id"]))
            if tid is None:
                continue
            seen.add(tid)
            planned, status = _dt(slot.get("planned_at")), STEP_STATUS.get(slot.get("step"))
            pos = int(slot["position"]) - 1  # Paddock counts from 1, Diwan's run order from 0
            e = existing.get(tid)
            if e is None:
                e = SessionEntry(session_id=session.id, team_id=tid, position=pos, planned_at=planned)
                db.add(e)
                changed += 1
            if e.position != pos:
                e.position = pos
                changed += 1
            if e.planned_at != planned:
                if e.planned_at is None or planned is None or planned > e.planned_at:
                    e.auto_called = False  # moved later: the automatic call goes out again
                e.planned_at = planned
                changed += 1
            # The guide's step moves the slot forward; with no step the slot keeps what the clock did (auto call)
            if status and e.status != status:
                e.status = status
                if status != "waiting":
                    e.auto_called = True  # Paddock already told the team (guide on the way)
                changed += 1
        for tid, e in existing.items():
            if tid not in seen:
                db.delete(e)
                changed += 1
        db.flush()
        # Qualifying times: one lap per team = its time in Paddock
        entries = {e.team_id: e for e in db.scalars(select(SessionEntry).where(SessionEntry.session_id == session.id))}
        times = {team_ids[str(q["team_id"])]: round(float(q["seconds"]) * 1000)
                 for q in data.get("qualifying") or [] if str(q["team_id"]) in team_ids}
        for tid, e in entries.items():
            laps = list(db.scalars(select(LapTime).where(LapTime.entry_id == e.id)))
            want = times.get(tid)
            if [lap.ms for lap in laps] == ([want] if want else []):
                continue
            for lap in laps:
                db.delete(lap)
            if want:
                db.add(LapTime(entry_id=e.id, ms=want))
            changed += 1
        if times and session.published_at is None:
            session.published_at, session.results_pushed = datetime.now().astimezone(), True
            changed += 1
        if not times and session.published_at is not None:
            session.published_at = None
            changed += 1
    return changed


def sync_bracket(db: Session, race: dict, team_ids: dict[str, int]) -> int:
    value = json.dumps({tier: (race.get(tier) or {}).get("bracket") or [] for tier in TIERS}, sort_keys=True)
    row = db.get(AppSetting, BRACKET_KEY)
    if row is not None and row.value == value:
        return 0
    if row is None:
        db.add(AppSetting(key=BRACKET_KEY, value=value))
    else:
        row.value = value
    return 1


def apply_feed(db: Session, feed: dict) -> dict:
    team_ids, teams = sync_teams(db, feed.get("teams") or [])
    db.flush()
    out = {
        "teams": teams,
        "schedule": sync_schedule(db, feed.get("schedule") or []),
        "race": sync_race(db, feed.get("race") or {}, team_ids),
        "bracket": sync_bracket(db, feed.get("race") or {}, team_ids),
    }
    db.commit()
    return {k: v for k, v in out.items() if v}


def sync_once() -> dict:
    """Fetch and apply the feed. Returns what changed ({} = nothing). Tells open apps when something did."""
    feed = fetch_feed()
    if feed is None:
        return {}
    with SessionLocal() as db:
        changed = apply_feed(db, feed)
    if changed:
        from app.realtime import manager, publish
        users = manager.online_user_ids()
        if {"race", "bracket", "teams"} & changed.keys():
            publish(users, {"type": "race.changed"})
        if "schedule" in changed:
            publish(users, {"type": "schedule.changed"})
    return changed


def bracket_json(db: Session) -> dict:
    row = db.get(AppSetting, BRACKET_KEY)
    return json.loads(row.value) if row else {tier: [] for tier in TIERS}


def make_secret() -> str:  # for scripts/tests
    return secrets.token_urlsafe(32)

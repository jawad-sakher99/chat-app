"""Race tab: track flag (P10.2), call to grid (P10.3), leaderboard (P10.4).

Everyone reads; organizers and admins change things. Every change is published over the
WebSocket so open apps update live; pushes only where the plan says so.
"""
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_role
from app.models import (
    FLAGS, POSTING_ROLES, RESULT_STATUSES, SLOT_STATUSES, TIERS, LapTime, RaceSession, SessionEntry, Team,
    TrackFlag, User,
)
from app.push import send_push
from app.realtime import manager, publish

router = APIRouter(prefix="/race", tags=["race"])
organizer = require_role(*POSTING_ROLES)


def name_of(user: User | None) -> str | None:
    return (user.display_name or user.username) if user else None


def everyone(db: Session) -> list[int]:
    return list(db.scalars(select(User.id).where(User.is_banned.is_(False))))


# ---------- Track flag ----------

FLAG_TEXT = {
    "GREEN": "🟢 GREEN FLAG · Track is running",
    "YELLOW": "🟡 YELLOW FLAG · Caution",
    "RED": "🔴 RED FLAG · Session stopped",
    "CHEQUERED": "🏁 CHEQUERED FLAG · Session over",
}


class FlagIn(BaseModel):
    flag: str = Field(pattern=f"^({'|'.join(FLAGS)})$")
    message: str | None = Field(default=None, max_length=140)

    @field_validator("message")
    @classmethod
    def blank_to_none(cls, v: str | None) -> str | None:
        return " ".join(v.split()) or None if v else None


class FlagOut(BaseModel):
    flag: str
    message: str | None
    set_by_name: str | None
    created_at: datetime | None


def _flag_out(db: Session, row: TrackFlag | None) -> FlagOut:
    if row is None:
        return FlagOut(flag="GREEN", message=None, set_by_name=None, created_at=None)
    return FlagOut(
        flag=row.flag,
        message=row.message,
        set_by_name=name_of(db.get(User, row.set_by)) if row.set_by else None,
        created_at=row.created_at,
    )


@router.get("/flag", response_model=FlagOut)
def current_flag(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(TrackFlag).order_by(TrackFlag.id.desc()).limit(1))
    return _flag_out(db, row)


@router.get("/flag/history", response_model=list[FlagOut])
def flag_history(_: User = Depends(organizer), db: Session = Depends(get_db)):
    rows = db.scalars(select(TrackFlag).order_by(TrackFlag.id.desc()).limit(50)).all()
    return [_flag_out(db, r) for r in rows]


@router.post("/flag", response_model=FlagOut, status_code=201)
def set_flag(body: FlagIn, me: User = Depends(organizer), db: Session = Depends(get_db)):
    """Change the track status: live banner for everyone + a push to everyone."""
    row = TrackFlag(flag=body.flag, message=body.message, set_by=me.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    out = _flag_out(db, row)
    publish(manager.online_user_ids(), {"type": "flag", "flag": out.model_dump(mode="json")})
    send_push(
        everyone(db),
        {"title": FLAG_TEXT[row.flag], "body": row.message or "", "url": "/race", "tag": "track-flag"},
    )
    return out


# ---------- Teams (public: name, number, tier; never invite codes) ----------

class TeamBrief(BaseModel):
    id: int
    name: str
    number: int
    tier: str
    paddock_id: str | None = None  # JAGP Paddock team ID (A-07); set = name and tier come from Paddock


@router.get("/teams", response_model=list[TeamBrief])
def list_teams(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [TeamBrief(id=t.id, name=t.name, number=t.number, tier=t.tier, paddock_id=t.paddock_id)
            for t in db.scalars(select(Team).order_by(Team.number))]


# ---------- Call to grid (P10.3) ----------

CALL_BEFORE = timedelta(minutes=10)


class SessionIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    tier: str = Field(pattern=f"^({'|'.join(TIERS)})$")

    @field_validator("name")
    @classmethod
    def clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name can't be empty")
        return v


class EntryIn(BaseModel):
    team_id: int
    planned_at: datetime | None = None

    @field_validator("planned_at")
    @classmethod
    def aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("Times need a timezone (ISO 8601 with an offset)")
        return v


class EntriesIn(BaseModel):
    entries: list[EntryIn] = Field(max_length=60)  # the whole run order, first to last


class StatusIn(BaseModel):
    status: str = Field(pattern=f"^({'|'.join(SLOT_STATUSES)})$")


class DelayIn(BaseModel):
    minutes: int = Field(ge=-120, le=240)


class EntryOut(BaseModel):
    id: int
    team_id: int
    team_name: str
    team_number: int
    position: int
    planned_at: datetime | None
    status: str
    called_at: datetime | None


class SessionOut(BaseModel):
    id: int
    name: str
    tier: str
    published_at: datetime | None  # leaderboard results public since (None = draft)
    entries: list[EntryOut]
    from_paddock: bool = False  # mirrored from JAGP Paddock (app/paddock_sync.py): read-only here


def _changed() -> None:
    """Open apps re-fetch the Race tab."""
    publish(manager.online_user_ids(), {"type": "race.changed"})


def _session_outs(db: Session, sessions: list[RaceSession]) -> list[SessionOut]:
    ids = [s.id for s in sessions]
    rows = db.execute(
        select(SessionEntry, Team)
        .join(Team, Team.id == SessionEntry.team_id)
        .where(SessionEntry.session_id.in_(ids))
        .order_by(SessionEntry.position)
    ).all() if ids else []
    by_session: dict[int, list[EntryOut]] = {i: [] for i in ids}
    for e, t in rows:
        by_session[e.session_id].append(EntryOut(
            id=e.id, team_id=t.id, team_name=t.name, team_number=t.number, position=e.position,
            planned_at=e.planned_at, status=e.status, called_at=e.called_at,
        ))
    return [
        SessionOut(id=s.id, name=s.name, tier=s.tier, published_at=s.published_at, entries=by_session[s.id],
                   from_paddock=s.paddock_key is not None)
        for s in sessions
    ]


def _get_session(db: Session, session_id: int, edit: bool = False) -> RaceSession:
    session = db.get(RaceSession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if edit and session.paddock_key is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Managed in JAGP Paddock: change it there (paddock.jagp.live)")
    return session


def _editable_entry(db: Session, entry: SessionEntry) -> SessionEntry:
    """A slot of a session mirrored from Paddock can't be changed here."""
    _get_session(db, entry.session_id, edit=True)
    return entry


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _session_outs(db, list(db.scalars(select(RaceSession).order_by(RaceSession.id))))


@router.post("/sessions", response_model=SessionOut, status_code=201)
def create_session(body: SessionIn, _: User = Depends(organizer), db: Session = Depends(get_db)):
    session = RaceSession(name=body.name, tier=body.tier)
    db.add(session)
    db.commit()
    _changed()
    return _session_outs(db, [session])[0]


@router.patch("/sessions/{session_id}", response_model=SessionOut)
def rename_session(
    session_id: int, body: SessionIn, _: User = Depends(organizer), db: Session = Depends(get_db)
):
    session = _get_session(db, session_id, edit=True)
    if body.tier != session.tier and db.scalar(
        select(SessionEntry.id).where(SessionEntry.session_id == session.id).limit(1)
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Remove the teams before changing the tier")
    session.name, session.tier = body.name, body.tier
    db.commit()
    _changed()
    return _session_outs(db, [session])[0]


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: int, _: User = Depends(organizer), db: Session = Depends(get_db)):
    db.delete(_get_session(db, session_id, edit=True))
    db.commit()
    _changed()


@router.put("/sessions/{session_id}/entries", response_model=SessionOut)
def set_entries(
    session_id: int, body: EntriesIn, _: User = Depends(organizer), db: Session = Depends(get_db)
):
    """Replace the run order (add, remove, reorder, change times) in one call.

    Teams already in the session keep their status; a slot moved later is called again.
    """
    session = _get_session(db, session_id, edit=True)
    team_ids = [e.team_id for e in body.entries]
    if len(set(team_ids)) != len(team_ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A team can only be in the list once")
    tiers = dict(db.execute(select(Team.id, Team.tier).where(Team.id.in_(team_ids))).all()) if team_ids else {}
    for tid in team_ids:
        if tid not in tiers:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Team not found: {tid}")
        if tiers[tid] != session.tier:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Only {session.tier} teams can be in this session")
    existing = {e.team_id: e for e in db.scalars(select(SessionEntry).where(SessionEntry.session_id == session.id))}
    for e in existing.values():
        if e.team_id not in tiers:
            db.delete(e)
    # No unique index on position, so renumbering in place is safe.
    for pos, item in enumerate(body.entries):
        e = existing.get(item.team_id)
        if e is None:
            db.add(SessionEntry(session_id=session.id, team_id=item.team_id, position=pos, planned_at=item.planned_at))
            continue
        if item.planned_at != e.planned_at:
            if e.planned_at is None or item.planned_at is None or item.planned_at > e.planned_at:
                e.auto_called = False
            e.planned_at = item.planned_at
        e.position = pos
    db.commit()
    _changed()
    return _session_outs(db, [session])[0]


@router.post("/sessions/{session_id}/delay", response_model=SessionOut)
def delay_session(
    session_id: int, body: DelayIn, _: User = Depends(organizer), db: Session = Depends(get_db)
):
    """Shift every slot that hasn't run yet (waiting / called) by N minutes."""
    session = _get_session(db, session_id, edit=True)
    for e in db.scalars(select(SessionEntry).where(
        SessionEntry.session_id == session.id,
        SessionEntry.status.in_(("waiting", "called")),
        SessionEntry.planned_at.is_not(None),
    )):
        e.planned_at += timedelta(minutes=body.minutes)
        if body.minutes > 0 and e.status == "waiting":
            e.auto_called = False
    db.commit()
    _changed()
    return _session_outs(db, [session])[0]


def call_team(db: Session, entry: SessionEntry, now: datetime) -> None:
    """Mark the slot called and push ONLY to that team's members. Caller commits."""
    session = db.get(RaceSession, entry.session_id)
    team = db.get(Team, entry.team_id)
    entry.status, entry.called_at, entry.auto_called = "called", now, True
    minutes = round((entry.planned_at - now).total_seconds() / 60) if entry.planned_at else 0
    when = f"you're up in {minutes} min" if minutes >= 1 else "you're up now"
    members = list(db.scalars(select(User.id).where(User.team_id == team.id, User.is_banned.is_(False))))
    send_push(members, {
        "title": f"🏁 {session.name}: Team {team.number:02d}, {when}",
        "body": f"{team.name}: go to the grid.",
        "url": "/race",
        "tag": f"grid-{entry.id}",
    })


@router.post("/entries/{entry_id}/status", response_model=SessionOut)
def set_status(
    entry_id: int, body: StatusIn, _: User = Depends(organizer), db: Session = Depends(get_db)
):
    """waiting → called → on_track → done / skipped. "called" pushes to the team."""
    entry = db.get(SessionEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")
    _editable_entry(db, entry)
    if body.status == "called":
        call_team(db, entry, datetime.now(timezone.utc))
    else:
        entry.status = body.status
        if body.status == "waiting":
            entry.auto_called = False  # back in the queue: the automatic call fires again
    db.commit()
    _changed()
    return _session_outs(db, [db.get(RaceSession, entry.session_id)])[0]


def send_due_calls(db: Session, now: datetime | None = None) -> int:
    """Automatic call 10 min before the planned time (run by the reminder loop)."""
    now = now or datetime.now(timezone.utc)
    due = db.scalars(select(SessionEntry).where(
        SessionEntry.status == "waiting",
        SessionEntry.auto_called.is_(False),
        SessionEntry.planned_at.is_not(None),
        SessionEntry.planned_at <= now + CALL_BEFORE,
        SessionEntry.planned_at > now - CALL_BEFORE,  # long past: don't page anyone
    ).with_for_update(skip_locked=True)).all()
    for entry in due:
        call_team(db, entry, now)
    db.commit()
    return len(due)


# ---------- Leaderboard (P10.4) ----------

LAP_RE = re.compile(r"^(?:(\d{1,2}):)?(\d{1,2})(?:\.(\d{1,3}))?$")


def parse_lap(text: str) -> int:
    """"1:23.456" / "83.456" / "1:23" -> milliseconds. ValueError if it isn't a lap time."""
    m = LAP_RE.match(text.strip())
    if not m:
        raise ValueError("Lap time must look like 1:23.456")
    minutes, seconds = int(m[1] or 0), int(m[2])
    if m[1] is not None and seconds >= 60:
        raise ValueError("Seconds must be below 60")
    ms = (minutes * 60 + seconds) * 1000 + int((m[3] or "0").ljust(3, "0"))
    if ms <= 0:
        raise ValueError("Lap time must be above zero")
    return ms


class LapIn(BaseModel):
    time: str = Field(max_length=12)

    @field_validator("time")
    @classmethod
    def valid(cls, v: str) -> str:
        parse_lap(v)
        return v


class ResultIn(BaseModel):
    result_status: str | None = Field(default=None, pattern=f"^({'|'.join(RESULT_STATUSES)})$")


class LapOut(BaseModel):
    id: int
    ms: int


class ResultRow(BaseModel):
    entry_id: int
    team_id: int
    team_name: str
    team_number: int
    rank: int | None  # None = not classified (no lap, or DNF / DSQ / DNS)
    best_ms: int | None
    gap_ms: int | None  # behind the leader
    result_status: str | None
    laps: list[LapOut]


class ResultsOut(BaseModel):
    session_id: int
    name: str
    tier: str
    published_at: datetime | None
    rows: list[ResultRow]  # empty for participants while the results are a draft


STATUS_ORDER = {None: 0, "DNF": 1, "DNS": 2, "DSQ": 3}


def rank_rows(rows: list[ResultRow]) -> list[ResultRow]:
    """Classified (no status, has a lap) by best lap; then no lap; then DNF, DNS, DSQ."""
    def key(r: ResultRow):
        classified = r.result_status is None and r.best_ms is not None
        return (0 if classified else 1, STATUS_ORDER[r.result_status], r.best_ms or 0, r.team_number)

    rows = sorted(rows, key=key)
    leader = next((r.best_ms for r in rows if r.result_status is None and r.best_ms), None)
    rank = 0
    for r in rows:
        if r.result_status is None and r.best_ms is not None:
            rank += 1
            r.rank, r.gap_ms = rank, r.best_ms - leader
    return rows


def session_results(db: Session, session: RaceSession) -> list[ResultRow]:
    rows = db.execute(
        select(SessionEntry, Team).join(Team, Team.id == SessionEntry.team_id)
        .where(SessionEntry.session_id == session.id)
    ).all()
    laps: dict[int, list[LapOut]] = {}
    if rows:
        for lap in db.scalars(
            select(LapTime).where(LapTime.entry_id.in_([e.id for e, _ in rows])).order_by(LapTime.id)
        ):
            laps.setdefault(lap.entry_id, []).append(LapOut(id=lap.id, ms=lap.ms))
    out = [
        ResultRow(
            entry_id=e.id, team_id=t.id, team_name=t.name, team_number=t.number, rank=None,
            best_ms=min((x.ms for x in laps.get(e.id, [])), default=None), gap_ms=None,
            result_status=e.result_status, laps=laps.get(e.id, []),
        )
        for e, t in rows
    ]
    return rank_rows(out)


@router.get("/sessions/{session_id}/results", response_model=ResultsOut)
def get_results(session_id: int, me: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = _get_session(db, session_id)
    visible = session.published_at is not None or me.role in POSTING_ROLES
    return ResultsOut(
        session_id=session.id, name=session.name, tier=session.tier, published_at=session.published_at,
        rows=session_results(db, session) if visible else [],
    )


def _get_entry(db: Session, entry_id: int) -> SessionEntry:
    entry = db.get(SessionEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")
    return entry


@router.post("/entries/{entry_id}/laps", status_code=201)
def add_lap(entry_id: int, body: LapIn, me: User = Depends(organizer), db: Session = Depends(get_db)):
    entry = _editable_entry(db, _get_entry(db, entry_id))
    db.add(LapTime(entry_id=entry.id, ms=parse_lap(body.time), created_by=me.id))
    db.commit()
    _changed()
    return {"ok": True}


@router.delete("/laps/{lap_id}", status_code=204)
def delete_lap(lap_id: int, _: User = Depends(organizer), db: Session = Depends(get_db)):
    lap = db.get(LapTime, lap_id)
    if lap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lap not found")
    _editable_entry(db, _get_entry(db, lap.entry_id))
    db.delete(lap)
    db.commit()
    _changed()


@router.put("/entries/{entry_id}/result")
def set_result(entry_id: int, body: ResultIn, _: User = Depends(organizer), db: Session = Depends(get_db)):
    _editable_entry(db, _get_entry(db, entry_id)).result_status = body.result_status
    db.commit()
    _changed()
    return {"ok": True}


@router.post("/sessions/{session_id}/publish", response_model=SessionOut)
def publish_results(session_id: int, _: User = Depends(organizer), db: Session = Depends(get_db)):
    """Make the results public. Everyone gets ONE push, the first time only."""
    session = _get_session(db, session_id, edit=True)
    if session.published_at is None:
        session.published_at = datetime.now(timezone.utc)
    first = not session.results_pushed
    session.results_pushed = True
    db.commit()
    _changed()
    if first:
        rows = session_results(db, session)
        winner = next((r for r in rows if r.rank == 1), None)
        send_push(everyone(db), {
            "title": f"🏆 Results: {session.name} ({session.tier})",
            "body": f"P1: {winner.team_name}" if winner else "The results are out.",
            "url": "/race",
            "tag": f"results-{session.id}",
        })
    return _session_outs(db, [session])[0]


@router.post("/sessions/{session_id}/unpublish", response_model=SessionOut)
def unpublish_results(session_id: int, _: User = Depends(organizer), db: Session = Depends(get_db)):
    """Back to draft for corrections (no push when published again)."""
    session = _get_session(db, session_id, edit=True)
    session.published_at = None
    db.commit()
    _changed()
    return _session_outs(db, [session])[0]


# ---------- Knockout bracket (from JAGP Paddock, read-only) ----------

class BracketTeam(BaseModel):
    team_id: int | None = None
    name: str | None = None
    number: int | None = None
    paddock_id: str | None = None
    seed: int | None = None
    bye: bool = False


class BracketMatch(BaseModel):
    key: str
    a: BracketTeam
    b: BracketTeam
    winner: int | None = None  # Diwan team id


class BracketRound(BaseModel):
    name: str
    layout: str
    matches: list[BracketMatch]


@router.get("/bracket", response_model=dict[str, list[BracketRound]])
def get_bracket(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Round of 32 to the final for each tier, as JAGP Paddock has it (empty until qualifying times are in)."""
    from app.paddock_sync import bracket_json
    raw = bracket_json(db)
    teams = {t.paddock_id: t for t in db.scalars(select(Team).where(Team.paddock_id.is_not(None)))}

    def side(s: dict) -> BracketTeam:
        t = teams.get(s.get("id"))
        return BracketTeam(team_id=t.id if t else None, name=t.name if t else None, number=t.number if t else None,
                           paddock_id=s.get("id"), seed=s.get("seed"), bye=bool(s.get("bye")))

    out: dict[str, list[BracketRound]] = {}
    for tier in TIERS:
        out[tier] = [
            BracketRound(name=r["name"], layout=r["layout"], matches=[
                BracketMatch(key=m["key"], a=side(m["a"]), b=side(m["b"]),
                             winner=teams[m["winner"]].id if m.get("winner") in teams else None)
                for m in r["matches"]])
            for r in raw.get(tier) or []
        ]
    return out

"""Measure the important endpoints against a LOCAL API started with PERF_LOG=1.

    .venv\\Scripts\\python scripts/perf_measure.py before   # prints a markdown table

Uses the seed data (scripts/seed_load.py). Numbers are medians of RUNS requests:
server time, time spent in SQL, SQL query count, response size.
"""
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.models import Chat, ChatMember, Message, User  # noqa: E402
from app.security import create_access_token  # noqa: E402
from seed_load import require_local  # noqa: E402

API = "http://127.0.0.1:8000"
RUNS, WARMUP = 15, 2
TIMING = re.compile(r'app;dur=([\d.]+), db;dur=([\d.]+);desc="(\d+) queries"')


def setup() -> dict:
    with SessionLocal() as db:
        user = lambda name: db.scalar(select(User).where(User.username == name))  # noqa: E731
        p, admin = user("seed_p001"), user("seed_admin1")
        # The busiest member: most chats (organizers are in Announcements, Radio and DMs).
        busy_id = db.scalar(
            select(ChatMember.user_id).join(User, User.id == ChatMember.user_id)
            .where(User.email.like("%@seed.load"))
            .group_by(ChatMember.user_id).order_by(func.count().desc()).limit(1)
        )
        busy = db.get(User, busy_id)
        chat_of = lambda kind: db.scalar(  # noqa: E731
            select(Chat.id).join(ChatMember, ChatMember.chat_id == Chat.id)
            .where(Chat.kind == kind, ChatMember.user_id == p.id).limit(1)
        )
        ann, team, dm = chat_of("announcements"), chat_of("team"), chat_of("direct")
        team_ids = db.scalars(select(Message.id).where(Message.chat_id == team).order_by(Message.id)).all()
        return {
            "p": create_access_token(p), "admin": create_access_token(admin),
            "busy": create_access_token(busy), "busy_chats": db.scalar(
                select(func.count()).select_from(ChatMember).where(ChatMember.user_id == busy.id)),
            "ann": ann, "team": team, "dm": dm, "middle": team_ids[len(team_ids) // 2],
        }


def run(name: str, method: str, path: str, token: str | None = None, body_fn=None, runs=RUNS) -> dict:
    samples = []
    for i in range(WARMUP + runs):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        r = requests.request(method, API + path, headers=headers, json=body_fn(i) if body_fn else None)
        assert r.status_code < 400, (name, r.status_code, r.text[:200])
        m = TIMING.search(r.headers.get("Server-Timing", ""))
        assert m, "Start the API with PERF_LOG=1"
        if i >= WARMUP:
            samples.append((float(m[1]), float(m[2]), int(m[3]), len(r.content)))
    med = lambda k: statistics.median(s[k] for s in samples)  # noqa: E731
    return {"endpoint": name, "ms": med(0), "db_ms": med(1), "queries": med(2), "kb": med(3) / 1024}


def main(label: str) -> None:
    require_local()
    s = setup()
    rows = [
        run("POST /auth/login", "POST", "/auth/login",
            body_fn=lambda i: {"email": f"seed_p{i + 2:03}@seed.load", "password": "seedpass123"},
            runs=6),  # login is rate-limited to 10 per minute per IP
        run("GET /chats (participant)", "GET", "/chats", s["p"]),
        run(f"GET /chats (busiest user, {s['busy_chats']} chats)", "GET", "/chats", s["busy"]),
        run("GET /chats/{id} (Announcements)", "GET", f"/chats/{s['ann']}", s["p"]),
        run("GET messages: Announcements, latest 50", "GET", f"/chats/{s['ann']}/messages", s["p"]),
        run("GET messages: team, older page", "GET",
            f"/chats/{s['team']}/messages?before_id={s['middle']}", s["p"]),
        run("GET messages: DM, latest 50", "GET", f"/chats/{s['dm']}/messages", s["p"]),
        run("POST send message (team)", "POST", f"/chats/{s['team']}/messages", s["p"],
            body_fn=lambda i: {"text": f"perf {label} {i}"}),
        run("POST mark read", "POST", f"/chats/{s['team']}/read", s["p"],
            body_fn=lambda i: {"message_id": 2**31 - 1}),
        run("GET /schedule", "GET", "/schedule", s["p"]),
        run("GET /admin/stats", "GET", "/admin/stats", s["admin"]),
        run("GET /admin/users", "GET", "/admin/users", s["admin"]),
        # Search. Seed text uses ~25 words, so a word hits ~1 in 5 messages: a worst case.
        run("Search people: prefix 'seed_p0'", "GET", "/users/search?q=seed_p0", s["p"]),
        run("Search people: team 'team 07'", "GET", "/users/search?q=team%2007", s["p"]),
        run("Search people: contains 'p05'", "GET", "/users/search?q=p05", s["p"]),
        run("Search messages: all chats, common word", "GET", "/search/messages?q=lidar", s["busy"]),
        run("Search messages: all chats, partial word", "GET", "/search/messages?q=batter", s["busy"]),
        run("Search messages: all chats, 2 words", "GET", "/search/messages?q=brakes%20tune", s["busy"]),
        run("Search messages: all chats, page 3", "GET",
            "/search/messages?q=lidar&offset=40", s["busy"]),
        run("Search messages: no hits", "GET", "/search/messages?q=xyzzy", s["busy"]),
        run("Search messages: one chat (Announcements)", "GET",
            f"/search/messages?q=motor&chat_id={s['ann']}", s["p"]),
    ]
    print(f"### {label}")
    print("| Endpoint | ms | SQL ms | queries | KB |\n|---|---:|---:|---:|---:|")
    for r in rows:
        print(f"| {r['endpoint']} | {r['ms']:.1f} | {r['db_ms']:.1f} | {r['queries']:.0f} | {r['kb']:.1f} |")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "run")

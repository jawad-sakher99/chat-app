"""Load-test data for the LOCAL database only (refuses any other host).

    .venv\\Scripts\\python scripts/seed_load.py           # add ~100 users, 20 teams, ~30k messages
    .venv\\Scripts\\python scripts/seed_load.py --remove  # delete all of it again

Everything it creates is tagged so --remove finds it: users *@seed.load, teams "Seed Team NN",
events "[seed] ...". Their DMs, team groups, messages, reactions and read positions go too.
"""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import bindparam, delete, insert, select, text, update  # noqa: E402

from app import channels  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.models import Chat, ChatMember, Event, Message, Reaction, Team, User  # noqa: E402
from app.security import hash_password, new_invite_code  # noqa: E402

DOMAIN = "seed.load"
TEAMS, PER_TEAM, ORGANIZERS, ADMINS = 20, 4, 17, 3  # 80 + 17 + 3 = 100 users
DMS = 200
MSGS_ANNOUNCEMENTS, MSGS_PER_TEAM, MSGS_PER_DM = 1500, 650, 78  # ~30k in total
REACTIONS, EVENTS = 6000, 50
EMOJIS = ["👍", "❤️", "😂", "🔥", "🏁", "👀"]
WORDS = ("car lap sensor test track pit tyres battery ros lidar code merge camera "
         "session ready late now ok meeting brakes motor wheel map tune").split()


def require_local() -> None:
    host = urlparse(settings.database_url.replace("+psycopg", "")).hostname
    if host not in ("localhost", "127.0.0.1", "::1"):
        sys.exit(f"Refusing: DATABASE_URL points at {host!r}. This script is for the local DB only.")


def sentence(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(3, 14))).capitalize()


def seed() -> None:
    rng = random.Random(2027)
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=14)
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email.like(f"%@{DOMAIN}")).limit(1)):
            sys.exit("Seed data already exists. Run with --remove first.")
        pw = hash_password("seedpass123")  # bcrypt once, shared by all seed users

        teams = [
            Team(name=f"Seed Team {i:02}", number=9000 + i, tier=("COCKPIT", "AUTONOMA")[i % 2],
                 invite_code=new_invite_code())
            for i in range(1, TEAMS + 1)
        ]
        db.add_all(teams)
        db.flush()

        users = [User(email=f"seed_admin{i}@{DOMAIN}", username=f"seed_admin{i}", role="admin",
                      password_hash=pw) for i in range(1, ADMINS + 1)]
        users += [User(email=f"seed_org{i:02}@{DOMAIN}", username=f"seed_org{i:02}", role="organizer",
                       password_hash=pw) for i in range(1, ORGANIZERS + 1)]
        participants = []
        for t in teams:
            for j in range(PER_TEAM):
                n = (t.number - 9000 - 1) * PER_TEAM + j + 1
                participants.append(User(email=f"seed_p{n:03}@{DOMAIN}", username=f"seed_p{n:03}",
                                         display_name=f"Seed P{n:03}", team_id=t.id, password_hash=pw))
        users += participants
        db.add_all(users)
        db.flush()

        # Chats: Announcements + Radio (exist), one group per team, ~200 DMs.
        announcements, radio = channels.announcements(db), channels.radio(db)
        members: dict[int, list[int]] = {announcements.id: [u.id for u in users]}
        members[radio.id] = [u.id for u in users if u.role != "participant"]
        team_chats = []
        for t in teams:
            chat = channels.create_team_chat(db, t)
            team_chats.append(chat)
            members[chat.id] = [u.id for u in participants if u.team_id == t.id]
        pairs = set()
        while len(pairs) < DMS:
            a, b = rng.sample(users, 2)
            pairs.add((min(a.id, b.id), max(a.id, b.id)))
        dms = [Chat(is_group=False, kind="direct", direct_key=f"{a}:{b}") for a, b in sorted(pairs)]
        db.add_all(dms)
        db.flush()
        for chat, (a, b) in zip(dms, sorted(pairs)):
            members[chat.id] = [a, b]
        db.execute(insert(ChatMember), [
            {"chat_id": cid, "user_id": uid} for cid, uids in members.items() for uid in uids
        ])

        # Messages, all chats mixed and inserted in time order (ids grow with time, like real use).
        posters = [u.id for u in users if u.role != "participant"]
        plan = [(announcements.id, posters)] * MSGS_ANNOUNCEMENTS
        plan += [(c.id, members[c.id]) for c in team_chats for _ in range(MSGS_PER_TEAM)]
        plan += [(c.id, members[c.id]) for c in dms for _ in range(MSGS_PER_DM)]
        span = (now - start).total_seconds()
        times = sorted(start + timedelta(seconds=rng.random() * span) for _ in plan)
        rng.shuffle(plan)
        rows = [{"chat_id": cid, "sender_id": rng.choice(senders), "text": sentence(rng), "created_at": t}
                for (cid, senders), t in zip(plan, times)]
        ids = []
        for i in range(0, len(rows), 5000):
            ids += db.scalars(insert(Message).returning(Message.id, sort_by_parameter_order=True),
                              rows[i:i + 5000]).all()
        by_chat: dict[int, list[int]] = {}
        for row, mid in zip(rows, ids):
            by_chat.setdefault(row["chat_id"], []).append(mid)

        # 5% replies to an earlier message in the same chat.
        replies = []
        for chat_ids in by_chat.values():
            for k in range(1, len(chat_ids)):
                if rng.random() < 0.05:
                    replies.append({"mid": chat_ids[k], "rid": chat_ids[rng.randrange(k)]})
        db.execute(update(Message.__table__).where(Message.__table__.c.id == bindparam("mid"))
                   .values(reply_to_id=bindparam("rid")),
                   replies)

        # Reactions from members of the message's chat.
        chat_of = {mid: row["chat_id"] for row, mid in zip(rows, ids)}
        seen = set()
        while len(seen) < REACTIONS:
            mid = rng.choice(ids)
            seen.add((mid, rng.choice(members[chat_of[mid]]), rng.choice(EMOJIS)))
        unique = {(m, u): e for m, u, e in seen}  # one reaction per user per message
        db.execute(insert(Reaction), [{"message_id": m, "user_id": u, "emoji": e} for (m, u), e in unique.items()])

        # Read positions: most people are up to date, some are behind.
        reads = []
        for cid, uids in members.items():
            chat_ids = by_chat.get(cid)
            for uid in uids:
                if chat_ids:
                    cut = len(chat_ids) - 1 - (0 if rng.random() < 0.7 else rng.randrange(min(60, len(chat_ids))))
                    reads.append({"c": cid, "u": uid, "r": chat_ids[cut]})
        db.execute(update(ChatMember.__table__)
                   .where(ChatMember.__table__.c.chat_id == bindparam("c"), ChatMember.__table__.c.user_id == bindparam("u"))
                   .values(last_read_message_id=bindparam("r"))
                   , reads)

        # Schedule: 50 events over a week around now.
        audiences = ["all", "all", "COCKPIT", "AUTONOMA", "organizers"]
        db.add_all([
            Event(title=f"[seed] Session {i:02}", location=f"Hall {rng.choice('ABCD')}",
                  starts_at=(st := now + timedelta(hours=rng.randint(-72, 96))),
                  ends_at=st + timedelta(minutes=rng.choice([30, 60, 90])),
                  audience=rng.choice(audiences), reminder_sent=True)
            for i in range(1, EVENTS + 1)
        ])
        db.commit()
        print(f"Seeded {len(users)} users, {TEAMS} teams, {len(dms)} DMs, {len(ids)} messages, "
              f"{len(unique)} reactions, {len(reads)} read positions, {EVENTS} events.")
    analyze()


def remove() -> None:
    with SessionLocal() as db:
        seed_users = select(User.id).where(User.email.like(f"%@{DOMAIN}"))
        seed_teams = select(Team.id).where(Team.name.like("Seed Team %"))
        dm_ids = select(ChatMember.chat_id).where(ChatMember.user_id.in_(seed_users))
        n_chats = db.execute(delete(Chat).where(
            (Chat.kind == "direct") & Chat.id.in_(dm_ids) | (Chat.kind == "team") & Chat.team_id.in_(seed_teams)
        )).rowcount
        n_users = db.execute(delete(User).where(User.email.like(f"%@{DOMAIN}"))).rowcount  # cascades
        n_teams = db.execute(delete(Team).where(Team.name.like("Seed Team %"))).rowcount
        n_events = db.execute(delete(Event).where(Event.title.like("[seed] %"))).rowcount
        db.commit()
        print(f"Removed {n_users} users, {n_teams} teams, {n_chats} chats, {n_events} events "
              "(their messages, reactions and memberships went with them).")
    analyze()


def analyze() -> None:
    """Refresh the planner's statistics so EXPLAIN reflects the new row counts."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("ANALYZE"))


if __name__ == "__main__":
    require_local()
    remove() if "--remove" in sys.argv else seed()

"""Push a reminder 15 minutes before each schedule event (P5.3).

A small loop inside the API process checks once a minute. `reminder_sent` makes sure
each event is reminded once (reset when an admin moves the event).

shortcut: runs in the single API process. With several servers each would send the
reminder; then use one worker / a cron job, or claim events with SELECT ... FOR UPDATE SKIP LOCKED.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.models import Event
from app.push import send_push
from app.routers.schedule import audience_user_ids

log = logging.getLogger(__name__)
REMIND_BEFORE = timedelta(minutes=15)
CHECK_EVERY_SECONDS = 60
EVENT_TZ = ZoneInfo("Asia/Amman")


def send_due_reminders(now: datetime | None = None) -> int:
    """Remind every event starting within the next 15 minutes. Returns how many."""
    now = now or datetime.now(timezone.utc)
    with SessionLocal() as db:
        due = db.scalars(
            select(Event).where(
                Event.reminder_sent.is_(False),
                Event.starts_at > now,
                Event.starts_at <= now + REMIND_BEFORE,
            )
        ).all()
        for event in due:
            minutes = max(1, round((event.starts_at - now).total_seconds() / 60))
            at = event.starts_at.astimezone(EVENT_TZ).strftime("%H:%M")
            where = f" · {event.location}" if event.location else ""
            send_push(
                audience_user_ids(db, event.audience),
                {
                    "title": f"⏱ In {minutes} min: {event.title}",
                    "body": f"{at}{where}",
                    "url": "/schedule",
                    "tag": f"event-{event.id}",
                },
            )
            event.reminder_sent = True
        db.commit()
        return len(due)


def send_due_grid_calls() -> int:
    """Call to grid (P10.3): automatic call 10 min before each slot."""
    from app.realtime import manager, publish
    from app.routers.race import send_due_calls

    with SessionLocal() as db:
        n = send_due_calls(db)
    if n:
        publish(manager.online_user_ids(), {"type": "race.changed"})
    return n


async def reminder_loop() -> None:
    while True:
        try:
            sent = await run_in_threadpool(send_due_reminders)
            if sent:
                log.info("Sent reminders for %d event(s)", sent)
        except Exception:
            log.warning("Reminder check failed", exc_info=True)
        try:
            called = await run_in_threadpool(send_due_grid_calls)
            if called:
                log.info("Called %d team(s) to the grid", called)
        except Exception:
            log.warning("Grid call check failed", exc_info=True)
        try:
            from app.paddock_sync import sync_once
            changed = await run_in_threadpool(sync_once)
            if changed:
                log.info("Paddock sync: %s", changed)
        except Exception:
            log.warning("Paddock sync failed", exc_info=True)
        await asyncio.sleep(CHECK_EVERY_SECONDS)

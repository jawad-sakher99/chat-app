"""Opt-in request profiling (PERF_LOG=1, local only): SQL queries and time per request.

Each response gets `Server-Timing: app;dur=<ms>, db;dur=<ms>;desc="<n> queries"` and one log
line, so scripts/perf_measure.py can compare endpoints before / after a change.
"""
import contextvars
import logging
import time

from fastapi import FastAPI, Request
from sqlalchemy import event

from app.database import engine

log = logging.getLogger(__name__)
# [query count, seconds in SQL] for the current request. Shared by reference, so the worker
# thread that runs a sync endpoint (it gets a copy of the context) updates the same list.
_stats: contextvars.ContextVar[list | None] = contextvars.ContextVar("perf_stats", default=None)


def install(app: FastAPI) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info["perf_t0"] = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        stats = _stats.get()
        if stats is not None:
            stats[0] += 1
            stats[1] += time.perf_counter() - conn.info.pop("perf_t0", time.perf_counter())

    @app.middleware("http")
    async def perf(request: Request, call_next):
        stats = [0, 0.0]
        token = _stats.set(stats)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            _stats.reset(token)
        ms, db_ms = (time.perf_counter() - t0) * 1000, stats[1] * 1000
        response.headers["Server-Timing"] = f'app;dur={ms:.1f}, db;dur={db_ms:.1f};desc="{stats[0]} queries"'
        log.info("PERF %s %s %d queries db %.1f ms total %.1f ms",
                 request.method, request.url.path, stats[0], db_ms, ms)
        return response

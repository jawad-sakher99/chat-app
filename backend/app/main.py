import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.reminders import reminder_loop
from app.routers import admin, auth, chats, push, race, schedule, search, support, teams, users, ws

# Our own `app.*` loggers (e.g. push results) at INFO; uvicorn configures only its own.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(reminder_loop())  # schedule reminders (P5.3)
    yield
    task.cancel()


app = FastAPI(title="Diwan API", lifespan=lifespan)

# Biggest allowed request (10 MB image + form overhead). Checked BEFORE the body is read:
# otherwise Starlette spools any upload to disk first and only then do we see its size.
MAX_BODY_BYTES = 11 * 1024 * 1024


@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length")
        if length is None and "chunked" in request.headers.get("transfer-encoding", ""):
            return JSONResponse({"detail": "Content-Length required"}, status_code=411)
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            return JSONResponse({"detail": "File is too large"}, status_code=413)
    return await call_next(request)


if settings.perf_log:  # local profiling only (app/perf.py)
    from app import perf

    perf.install(app)

# JSON compresses ~5-8x: the chat list (every chat with its members) shrinks the most.
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Added after the size check, so CORS wraps it: browsers can then read the 413 error.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(chats.router)
app.include_router(ws.router)
app.include_router(push.router)
app.include_router(admin.router)
app.include_router(schedule.router)
app.include_router(search.router)
app.include_router(race.router)
app.include_router(support.router)
app.include_router(teams.router)


@app.get("/health")
def health():
    return {"status": "ok"}

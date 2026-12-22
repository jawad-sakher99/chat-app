<p align="center"><img src="frontend/public/logo.svg" alt="Diwan logo" width="140"></p>

# JAGP Diwan

**Live:** [chat.jagp.live](https://chat.jagp.live) (sign-up needs an invite code)

The official chat app for **JAGP 2027 – Jordan Autonomous Grand Prix** ([jagp.live](https://jagp.live)),
a 1:10-scale race for human-driven and autonomous cars, organised by the IEEE RAS JUST Student Chapter.
Team members (participants) and organizers use it to talk, get announcements, follow the schedule and coordinate on
race day. It is a PWA: installable on iPhone, Android and desktop, with push notifications.

Built by [Jawad Bani Amer](https://github.com/jawad-sakher99).

## Features

**For participants**
- Invite-code sign-up: each team gets a code; the email is confirmed with a 6-digit code before the account exists
- Team group created automatically, plus 1-to-1 messages
- **Announcements** channel pinned at the top (only organizers can post)
- **Schedule** of Academy sessions and race-day events, filtered by tier (COCKPIT / AUTONOMA), with reminders
- Real-time chat over WebSockets: typing indicator, read receipts, replies, forwards, edits, deletes, reactions,
  photos and voice notes
- Push notifications when the app is closed or in the background

**For organizers**
- **Radio**: hold-to-talk voice clips that play automatically for the other organizers (walkie-talkie)
- Can post in Announcements

**For admins** (`/admin`)
- Teams and invite codes (create, rename, regenerate), organizer code; create groups
- Users: roles, ban/unban (logs the person out everywhere), delete; delete any message
- Broadcast: an announcement plus a push notification to everyone
- Stats: users by role and team, notifications enabled, active today, messages per day

**Security:** bcrypt passwords, JWT with a per-user token version (a password reset logs out every device),
role checks on the server, rate limits per IP and per email, OTP stored hashed with limited tries,
upload size and type limits, HTTPS only.

## Stack

React + Vite + vite-plugin-pwa (frontend) · FastAPI + WebSockets (backend) · PostgreSQL + SQLAlchemy + Alembic ·
S3-compatible object storage (Garage locally, Backblaze B2 in production) · Web Push (VAPID) ·
email through the Resend API.

```
browser (React PWA) ──HTTPS──▶ FastAPI ──▶ PostgreSQL
        ▲   └──────WebSocket────┘   ├────▶ object storage ──presigned links──▶ browser
        │                            └────▶ email API (sign-up / reset codes)
        └── push notifications (Web Push via the browser's push service)
```

## Run locally

Requirements: Python 3.12, Node 22, Docker Desktop.

```bash
# 1. Database + object storage (project root)
cp .env.example .env                       # set passwords/secrets
docker compose up -d
cp backend/.env.example backend/.env       # match the values from .env
bash scripts/setup-storage.sh              # first time only: bucket + access key (Git Bash)

# 2. Backend (backend/)
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt     # macOS/Linux: .venv/bin/pip
.venv/Scripts/python scripts/generate_vapid_keys.py   # optional: paste into backend/.env for push
.venv/Scripts/alembic upgrade head
.venv/Scripts/python scripts/make_admin.py you@example.com   # first admin; prints the organizer code
.venv/Scripts/uvicorn app.main:app --reload --reload-dir app

# 3. Frontend (frontend/)
npm install
npm run dev                                # http://localhost:5173
```

Without `RESEND_API_KEY`, sign-up and reset codes are printed in the API log instead of being emailed.

Performance tools (local database only, in `backend/`): `scripts/seed_load.py` adds realistic test data (`--remove`
deletes it), `scripts/perf_measure.py` times the main endpoints, and `PERF_LOG=1` adds the SQL query count and time to
each response (`Server-Timing` header).

## Deploy

- **Railway** (target for the event): API service (`backend/railway.json`, runs `alembic upgrade head` before each
  deploy) and frontend service (`frontend/railway.json`, Dockerfile + Caddy), PostgreSQL in the same project.
- **Render / Vercel / Neon** (current): `render.yaml` blueprint for the API and the static site, Neon for PostgreSQL.
- **Storage:** Backblaze B2, private bucket (`S3_*` variables).
- `CORS_ORIGINS` is a JSON list of every frontend origin. `VITE_API_URL` is baked in at build time.

- **Sign in from JAGP Paddock** (optional): set `PADDOCK_SSO_SECRET` on the API to the same long random value as
  `DIWAN_SSO_SECRET` on Paddock's Supabase. Paddock's chat button then opens `<diwan>/#paddock=<ticket>` (a 2-minute
  signed ticket); `POST /auth/paddock` logs that person in by email, or makes their account (organizer, or participant
  in the Diwan team with the same name). The ticket must carry `email_verified: true`, a unique `jti` (each ticket
  works once) and `exp - iat` of at most 300 s; admin accounts are refused (they sign in with their password). Check it locally with
  `scripts/check_paddock_login.py`.

Secrets live only in `.env` files (git-ignored) and in the hosts' dashboards.

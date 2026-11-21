# Diwan

A WhatsApp-style chat app for a small group of friends, installable on phone and desktop as a PWA.

**Features:** email/password accounts · profiles with photo and "About" · find people by username ·
1-to-1 and group chats · real-time messages over WebSockets · typing indicator · read receipts and
unread badges · reply and forward · edit (15 min) and delete for everyone · emoji reactions ·
photo messages · voice notes · push notifications when the app is closed · dark/light theme.

**Stack:** React + Vite + vite-plugin-pwa (frontend) · FastAPI + WebSockets (backend) ·
PostgreSQL + SQLAlchemy + Alembic · S3-compatible object storage (Garage locally, Backblaze B2 in
production) · Web Push (VAPID).

```
browser (React PWA) ──HTTPS──▶ FastAPI ──▶ PostgreSQL
        ▲   └──────WebSocket────┘   └─────▶ object storage ──presigned links──▶ browser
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
.venv/Scripts/uvicorn app.main:app --reload --reload-dir app

# 3. Frontend (frontend/)
npm install
npm run dev                                # http://localhost:5173
```

## Deploy

- **Backend:** Render web service `diwan-api` (`render.yaml` blueprint; runs `alembic upgrade head` on each deploy)
- **Database:** Neon (paste its connection string as `DATABASE_URL`)
- **Storage:** Backblaze B2, private bucket (`S3_*` variables; endpoint `https://s3.<region>.backblazeb2.com`)
- **Frontend:** Render static site `diwan` (same blueprint) at `https://diwan.onrender.com`;
  Vercel (`https://diwan-jo.vercel.app`) also works, since `vercel.app` is blocked on some networks.
  Both build `frontend/` with `VITE_API_URL=https://diwan-api.onrender.com`.
- **CORS:** `CORS_ORIGINS` on `diwan-api` is a JSON list of every frontend origin, e.g.
  `["https://diwan.onrender.com","https://diwan-jo.vercel.app"]`

Secrets live only in `.env` files (git-ignored) and in the hosts' dashboards.

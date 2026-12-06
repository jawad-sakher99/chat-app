import os

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables / the .env file.

    Locally they come from backend/.env; in production from the host's dashboard
    (Render). Nothing secret is ever committed.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, v: str) -> str:
        # Hosts like Neon give "postgresql://..." (or "postgres://..."); SQLAlchemy needs
        # the driver name to use psycopg 3. This lets you paste the host's URL unchanged.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    cors_origins: list[str] = ["http://localhost:5173"]
    # Header holding the real client IP, set (overwritten) by the host's own proxy.
    # Railway: "X-Real-IP". Empty = use the TCP peer address (local dev, or behind
    # uvicorn --proxy-headers). Never point this at a header clients can set themselves.
    client_ip_header: str = ""
    # Local profiling: SQL query count + timings per request (app/perf.py). Never in production.
    perf_log: bool = False

    @field_validator("client_ip_header")
    @classmethod
    def railway_default(cls, v: str) -> str:
        # Fail closed on Railway: if the variable was forgotten, still use the header its
        # edge sets. Otherwise the fallback (uvicorn's proxy-header address) can be faked.
        if not v.strip() and os.environ.get("RAILWAY_PROJECT_ID"):
            return "X-Real-IP"
        return v.strip()

    # Email (Resend HTTP API). Without a key, emails are only written to the log (local dev).
    resend_api_key: str = ""
    email_from: str = "JAGP Diwan <noreply@jagp.live>"

    # S3-compatible object storage (local Garage, Backblaze B2 in production, AWS S3, ...)
    # The region must match the provider's (B2: the part of the endpoint like "us-east-005").
    s3_endpoint_url: str
    s3_region: str = "auto"
    s3_bucket: str
    s3_access_key_id: str
    s3_secret_access_key: str
    s3_url_expire_seconds: int = 60 * 60  # how long a download link stays valid

    # Sign in from JAGP Paddock (POST /auth/paddock). The same secret is set as DIWAN_SSO_SECRET on Paddock's
    # Supabase function "diwan", which signs a 2-minute ticket for the person signed in there. Empty = turned off.
    paddock_sso_secret: str = ""
    # Paddock's read-only feed (Supabase function "diwan-feed"), fetched once a minute with the same secret. Teams,
    # the Academy and race-day schedule, run order, qualifying times and the knockout bracket come from there.
    paddock_feed_url: str = "https://dmwhtoaovexxygjbsjqi.supabase.co/functions/v1/diwan-feed"

    # Web Push (VAPID). Optional: if the keys are empty, push notifications are disabled.
    # Generate with: python scripts/generate_vapid_keys.py
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:admin@example.com"  # contact for push services
    # Push subscription URLs must be on one of these hosts (or a subdomain), over https.
    push_allowed_hosts: list[str] = [
        "fcm.googleapis.com",  # Chrome, Edge (Android), Brave…
        "push.services.mozilla.com",  # Firefox
        "push.apple.com",  # Safari / iPhone
        "notify.windows.com",  # Edge (Windows)
    ]


settings = Settings()

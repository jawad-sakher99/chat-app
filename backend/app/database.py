from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# Fits Neon (pooled URL, PgBouncer) now and Railway Postgres later, one API process:
# - pool_size + max_overflow = at most 15 connections; requests wait (pool_timeout) beyond that.
# - pool_pre_ping: test a connection before use (Neon closes idle ones when it scales to zero).
# - pool_recycle: replace connections older than 5 min, before a proxy drops them silently.
# - connect_timeout: fail in 10 s instead of hanging if the database is unreachable.
# The 15 s statement timeout is set on the database role (migration 0017), because Neon's
# pooled connections refuse per-session settings.
engine = create_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"connect_timeout": 10},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one DB session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

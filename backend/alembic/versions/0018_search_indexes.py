"""search: pg_trgm + full-text GIN indexes for people and message search

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-05

Additive only. pg_trgm is a trusted extension (PG 13+), so the database owner can
create it on Neon and Railway without superuser rights.
"""
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    # People search: ILIKE '%term%' on these columns uses the trigram index (3+ chars).
    op.execute("CREATE INDEX ix_users_username_trgm ON users USING gin (username gin_trgm_ops)")
    op.execute("CREATE INDEX ix_users_display_name_trgm ON users USING gin (display_name gin_trgm_ops)")
    op.execute("CREATE INDEX ix_teams_name_trgm ON teams USING gin (name gin_trgm_ops)")
    # Message search: whole words (stemmed) via full text, partial words via trigrams.
    # The tsvector is stored (generated column), not computed per row at search time:
    # rows that the planner rechecks then cost a cheap @@ instead of a to_tsvector() call.
    op.execute(
        "ALTER TABLE messages ADD COLUMN search_tsv tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
    )
    op.execute("CREATE INDEX ix_messages_search_tsv ON messages USING gin (search_tsv)")
    op.execute("CREATE INDEX ix_messages_text_trgm ON messages USING gin (text gin_trgm_ops)")


def downgrade() -> None:
    for name in (
        "ix_messages_text_trgm",
        "ix_messages_search_tsv",
        "ix_teams_name_trgm",
        "ix_users_display_name_trgm",
        "ix_users_username_trgm",
    ):
        op.execute(f"DROP INDEX IF EXISTS {name}")
    op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS search_tsv")
    # The extension stays: other objects may depend on it.

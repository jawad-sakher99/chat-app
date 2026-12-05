"""performance: foreign-key / stats indexes and a statement timeout

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-05

Measured with scripts/seed_load.py + perf_measure.py (see PROJECT_GUIDE "Performance").
"""
from alembic import op
from sqlalchemy import text

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Without these, deleting a user or a chat checks every message row (seq scan per row).
    op.create_index("ix_messages_sender_id", "messages", ["sender_id"])
    op.create_index(
        "ix_messages_reply_to_id", "messages", ["reply_to_id"],
        postgresql_where=text("reply_to_id IS NOT NULL"),
    )
    op.create_index("ix_messages_created_at", "messages", ["created_at"])  # admin stats
    op.create_index("ix_reactions_user_id", "reactions", ["user_id"])
    # A runaway query is stopped after 15 s instead of holding a connection forever.
    # Set on the role (not per session): Neon's pooled connections refuse session SETs.
    # A migration that needs longer can run `SET LOCAL statement_timeout = 0` first.
    op.execute("ALTER ROLE CURRENT_USER SET statement_timeout = '15s'")


def downgrade() -> None:
    op.execute("ALTER ROLE CURRENT_USER RESET statement_timeout")
    op.drop_index("ix_reactions_user_id", table_name="reactions")
    op.drop_index("ix_messages_created_at", table_name="messages")
    op.drop_index("ix_messages_reply_to_id", table_name="messages")
    op.drop_index("ix_messages_sender_id", table_name="messages")

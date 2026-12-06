"""JAGP Paddock sync: which teams, schedule events and race sessions come from Paddock

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-07

Additive only. NULL = made in Diwan (editable here); a value = mirrored from Paddock (read-only here, app/paddock_sync.py).
"""
import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("teams", sa.Column("paddock_id", sa.String(20)))
    op.create_index("uq_teams_paddock_id", "teams", ["paddock_id"], unique=True)
    op.add_column("events", sa.Column("paddock_key", sa.String(120)))
    op.create_index("uq_events_paddock_key", "events", ["paddock_key"], unique=True)
    op.add_column("race_sessions", sa.Column("paddock_key", sa.String(40)))
    op.create_index("uq_race_sessions_paddock_key", "race_sessions", ["paddock_key"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_race_sessions_paddock_key", "race_sessions")
    op.drop_column("race_sessions", "paddock_key")
    op.drop_index("uq_events_paddock_key", "events")
    op.drop_column("events", "paddock_key")
    op.drop_index("uq_teams_paddock_id", "teams")
    op.drop_column("teams", "paddock_id")

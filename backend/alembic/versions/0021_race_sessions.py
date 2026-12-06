"""race sessions and their run order (call to grid, P10.3)

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "race_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("tier", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("tier IN ('COCKPIT', 'AUTONOMA')", name="ck_race_sessions_tier"),
    )
    op.create_table(
        "session_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("race_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("planned_at", sa.DateTime(timezone=True), index=True),
        sa.Column("status", sa.String(10), server_default="waiting", nullable=False),
        sa.Column("auto_called", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('waiting', 'called', 'on_track', 'done', 'skipped')", name="ck_session_entries_status"
        ),
    )
    op.create_index("uq_session_entries_team", "session_entries", ["session_id", "team_id"], unique=True)
    op.create_index("ix_session_entries_team_id", "session_entries", ["team_id"])


def downgrade() -> None:
    op.drop_table("session_entries")
    op.drop_table("race_sessions")

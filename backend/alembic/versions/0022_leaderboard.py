"""leaderboard: lap times, DNF/DSQ/DNS, draft/published results (P10.4)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("race_sessions", sa.Column("published_at", sa.DateTime(timezone=True)))
    op.add_column(
        "race_sessions", sa.Column("results_pushed", sa.Boolean(), server_default="false", nullable=False)
    )
    op.add_column("session_entries", sa.Column("result_status", sa.String(3)))
    op.create_check_constraint(
        "ck_session_entries_result", "session_entries", "result_status IN ('DNF', 'DSQ', 'DNS')"
    )
    op.create_table(
        "lap_times",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "entry_id", sa.Integer(), sa.ForeignKey("session_entries.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("ms", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("ms > 0", name="ck_lap_times_ms"),
    )


def downgrade() -> None:
    op.drop_table("lap_times")
    op.drop_constraint("ck_session_entries_result", "session_entries")
    op.drop_column("session_entries", "result_status")
    op.drop_column("race_sessions", "results_pushed")
    op.drop_column("race_sessions", "published_at")

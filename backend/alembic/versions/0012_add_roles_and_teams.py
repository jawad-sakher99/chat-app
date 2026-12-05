"""add roles, teams and app_settings

Additive only: existing users become participants without a team. (The old data is
wiped by starting from a fresh database on Railway, not by a migration.)

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-05
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teams",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
        sa.Column("number", sa.Integer(), nullable=False, unique=True),
        sa.Column("tier", sa.String(10), nullable=False),
        sa.Column("invite_code", sa.String(16), nullable=False, unique=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("tier IN ('COCKPIT', 'AUTONOMA')", name="ck_teams_tier"),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(50), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("role", sa.String(12), nullable=False, server_default="participant"),
    )
    op.create_check_constraint(
        "ck_users_role", "users", "role IN ('participant', 'organizer', 'admin')"
    )
    op.add_column(
        "users",
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="SET NULL")),
    )
    op.create_index("ix_users_team_id", "users", ["team_id"])


def downgrade() -> None:
    op.drop_index("ix_users_team_id", table_name="users")
    op.drop_column("users", "team_id")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "role")
    op.drop_table("app_settings")
    op.drop_table("teams")

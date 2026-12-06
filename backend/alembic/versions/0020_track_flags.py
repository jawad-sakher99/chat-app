"""track flag history (P10.2)

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "track_flags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("flag", sa.String(10), nullable=False),
        sa.Column("message", sa.String(140)),
        sa.Column("set_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("flag IN ('GREEN', 'YELLOW', 'RED', 'CHEQUERED')", name="ck_track_flags_flag"),
    )


def downgrade() -> None:
    op.drop_table("track_flags")

"""add kind to messages (text / system)

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("kind", sa.String(10), server_default="text", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("messages", "kind")

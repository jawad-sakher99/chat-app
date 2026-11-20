"""add media_type and media_duration_ms to messages (voice notes)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("media_type", sa.String(50), nullable=True))
    op.add_column("messages", sa.Column("media_duration_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "media_duration_ms")
    op.drop_column("messages", "media_type")

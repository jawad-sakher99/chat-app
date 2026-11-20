"""add media_key, media_width, media_height to messages (image messages)

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("media_key", sa.String(255), nullable=True))
    op.add_column("messages", sa.Column("media_width", sa.Integer(), nullable=True))
    op.add_column("messages", sa.Column("media_height", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "media_height")
    op.drop_column("messages", "media_width")
    op.drop_column("messages", "media_key")

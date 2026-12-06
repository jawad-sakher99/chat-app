"""videos and files: original file name, size and video thumbnail on messages (P10.1)

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("media_name", sa.String(255)))
    op.add_column("messages", sa.Column("media_size", sa.Integer()))
    op.add_column("messages", sa.Column("thumb_key", sa.String(255)))


def downgrade() -> None:
    for col in ("thumb_key", "media_size", "media_name"):
        op.drop_column("messages", col)

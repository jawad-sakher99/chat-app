"""add last_read_message_id to chat_members (read receipts)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_members", sa.Column("last_read_message_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_members", "last_read_message_id")

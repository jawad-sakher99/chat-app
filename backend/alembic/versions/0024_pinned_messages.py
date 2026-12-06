"""pinned messages (P10.6)

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("pinned_at", sa.DateTime(timezone=True)))
    op.add_column("messages", sa.Column(
        "pinned_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")
    ))
    op.create_index(
        "ix_messages_pinned", "messages", ["chat_id"], postgresql_where=sa.text("pinned_at IS NOT NULL")
    )


def downgrade() -> None:
    op.drop_index("ix_messages_pinned", table_name="messages")
    op.drop_column("messages", "pinned_by")
    op.drop_column("messages", "pinned_at")

"""JAGP Paddock: shared groups for people who come from Paddock

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-09

Additive only. users.from_paddock: the account has signed in through JAGP Paddock (POST /auth/paddock) at least once.
chats.paddock_audience: an admin's choice of which Paddock people join this group automatically (NULL = nobody).
"""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("from_paddock", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("chats", sa.Column("paddock_audience", sa.String(15)))
    op.create_check_constraint(
        "ck_chats_paddock_audience", "chats",
        "paddock_audience IS NULL OR paddock_audience IN ('all', 'organizers', 'participants', 'COCKPIT', 'AUTONOMA')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_chats_paddock_audience", "chats", type_="check")
    op.drop_column("chats", "paddock_audience")
    op.drop_column("users", "from_paddock")

"""help desk: support chat kind + owner and resolved columns (P10.5)

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_chats_kind", "chats", type_="check")
    op.create_check_constraint(
        "ck_chats_kind", "chats", "kind IN ('direct', 'group', 'announcements', 'team', 'radio', 'support')"
    )
    op.add_column("chats", sa.Column(
        "support_team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="CASCADE"), unique=True
    ))
    op.add_column("chats", sa.Column(
        "support_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True
    ))
    op.add_column("chats", sa.Column("resolved_at", sa.DateTime(timezone=True)))
    op.add_column("chats", sa.Column(
        "resolved_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")
    ))


def downgrade() -> None:
    op.execute("DELETE FROM chats WHERE kind = 'support'")
    for col in ("resolved_by", "resolved_at", "support_user_id", "support_team_id"):
        op.drop_column("chats", col)
    op.drop_constraint("ck_chats_kind", "chats", type_="check")
    op.create_check_constraint(
        "ck_chats_kind", "chats", "kind IN ('direct', 'group', 'announcements', 'team', 'radio')"
    )

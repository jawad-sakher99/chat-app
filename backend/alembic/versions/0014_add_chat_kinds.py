"""add chats.kind and chats.team_id; create Announcements and team groups

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-05
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chats", sa.Column("kind", sa.String(15), nullable=False, server_default="direct")
    )
    op.create_check_constraint(
        "ck_chats_kind", "chats", "kind IN ('direct', 'group', 'announcements', 'team')"
    )
    op.add_column(
        "chats",
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("teams.id", ondelete="SET NULL")),
    )
    op.create_unique_constraint("chats_team_id_key", "chats", ["team_id"])
    op.create_index(
        "uq_chats_announcements", "chats", ["kind"], unique=True,
        postgresql_where=sa.text("kind = 'announcements'"),
    )
    op.execute("UPDATE chats SET kind = 'group' WHERE is_group")
    # The Announcements channel, with every existing user as a member.
    op.execute(
        "INSERT INTO chats (is_group, kind, name) VALUES (true, 'announcements', 'Announcements')"
    )
    op.execute(
        "INSERT INTO chat_members (chat_id, user_id) "
        "SELECT c.id, u.id FROM chats c, users u WHERE c.kind = 'announcements'"
    )
    # A group for every existing team, with its members.
    op.execute(
        "INSERT INTO chats (is_group, kind, name, team_id) "
        "SELECT true, 'team', t.name, t.id FROM teams t"
    )
    op.execute(
        "INSERT INTO chat_members (chat_id, user_id) "
        "SELECT c.id, u.id FROM chats c JOIN users u ON u.team_id = c.team_id WHERE c.kind = 'team'"
    )


def downgrade() -> None:
    op.execute("DELETE FROM chats WHERE kind IN ('announcements', 'team')")
    op.drop_index("uq_chats_announcements", table_name="chats")
    op.drop_constraint("chats_team_id_key", "chats", type_="unique")
    op.drop_column("chats", "team_id")
    op.drop_constraint("ck_chats_kind", "chats", type_="check")
    op.drop_column("chats", "kind")

"""radio chat kind (organizers' walkie-talkie)

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-05
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_chats_kind", "chats", type_="check")
    op.create_check_constraint(
        "ck_chats_kind", "chats", "kind IN ('direct', 'group', 'announcements', 'team', 'radio')"
    )
    op.create_index(
        "uq_chats_radio", "chats", ["kind"], unique=True, postgresql_where="kind = 'radio'"
    )
    # The Radio chat, with every organizer and admin in it.
    op.execute("INSERT INTO chats (is_group, kind, name) VALUES (true, 'radio', 'Radio')")
    op.execute(
        "INSERT INTO chat_members (chat_id, user_id) "
        "SELECT c.id, u.id FROM chats c, users u "
        "WHERE c.kind = 'radio' AND u.role IN ('organizer', 'admin')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM chats WHERE kind = 'radio'")  # members + messages cascade
    op.drop_index("uq_chats_radio", table_name="chats")
    op.drop_constraint("ck_chats_kind", "chats", type_="check")
    op.create_check_constraint(
        "ck_chats_kind", "chats", "kind IN ('direct', 'group', 'announcements', 'team')"
    )

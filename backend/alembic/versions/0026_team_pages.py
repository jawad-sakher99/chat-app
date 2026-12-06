"""team pages: description, team photo, car photo (P10.8)

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-06

Additive only.
"""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("teams", sa.Column("description", sa.String(300)))
    op.add_column("teams", sa.Column("photo_key", sa.String(255)))
    op.add_column("teams", sa.Column("car_photo_key", sa.String(255)))


def downgrade() -> None:
    for col in ("car_photo_key", "photo_key", "description"):
        op.drop_column("teams", col)

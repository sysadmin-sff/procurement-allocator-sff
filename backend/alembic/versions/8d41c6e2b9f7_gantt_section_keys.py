"""gantt sections get a stable key for the sync (ADR-0065, review fix)

The sync puts new crews into the «Монтаж» / «Бетон» sections. It found them
by name, which an admin can change; a fixed key does not change.

Revision ID: 8d41c6e2b9f7
Revises: 3e5363033b50
Create Date: 2026-12-14 23:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8d41c6e2b9f7"
down_revision: str | None = "3e5363033b50"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("gantt_sections", sa.Column("key", sa.String(length=20), nullable=True))
    op.create_unique_constraint("uq_gantt_sections_key", "gantt_sections", ["key"])
    op.execute("UPDATE gantt_sections SET key = 'mount' WHERE name = 'Монтаж'")
    op.execute("UPDATE gantt_sections SET key = 'concrete' WHERE name = 'Бетон'")


def downgrade() -> None:
    op.drop_constraint("uq_gantt_sections_key", "gantt_sections", type_="unique")
    op.drop_column("gantt_sections", "key")

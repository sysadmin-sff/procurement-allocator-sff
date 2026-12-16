"""gantt settings: the first day of tracking (owner, 2026-12-15)

Works that end before it are left out of the timeline and the problems list,
as the old gantt started its sheets at START_MONTH = 2026-10.

Revision ID: a7c3f1d2e8b4
Revises: 8d41c6e2b9f7
Create Date: 2026-12-15 01:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a7c3f1d2e8b4"
down_revision: str | None = "8d41c6e2b9f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "gantt_settings",
        sa.Column("track_from", sa.Date(), nullable=False, server_default=sa.text("'2026-10-01'")),
    )


def downgrade() -> None:
    op.drop_column("gantt_settings", "track_from")

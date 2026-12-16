"""Retain rows for the full workbook export."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "43fc12ec7692"
down_revision = "d301e99bc157"


def upgrade():
    op.add_column("installation_snapshots", sa.Column("raw_rows", JSONB(), nullable=True))


def downgrade():
    op.drop_column("installation_snapshots", "raw_rows")

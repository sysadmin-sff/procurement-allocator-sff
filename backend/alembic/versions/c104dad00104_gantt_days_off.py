"""Shared visual days off for Gantt."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "c104dad00104"
down_revision = "b103dad00103"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "gantt_settings",
        sa.Column("days_off", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def downgrade():
    op.drop_column("gantt_settings", "days_off")

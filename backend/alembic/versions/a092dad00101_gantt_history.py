"""Gantt audit and event cursor."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "a092dad00101"
down_revision = "f09b5e2317a8"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "gantt_history",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lead_id", sa.BigInteger),
        sa.Column("number", sa.Text),
        sa.Column("actor", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("changes", JSONB, nullable=False),
        sa.Column("reflection", sa.Text),
    )
    op.create_index("ix_gantt_history_at", "gantt_history", ["at"])
    op.create_index("ix_gantt_history_lead", "gantt_history", ["lead_id", "at"])
    op.create_table(
        "gantt_history_cursor",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("gantt_history_cursor")
    op.drop_table("gantt_history")

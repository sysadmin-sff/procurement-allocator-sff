"""Payment schedule, ADR-0110."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "e110dad00110"
down_revision = "d106dad00106"
branch_labels = depends_on = None


def upgrade():
    op.add_column("gantt_deals", sa.Column("payment_statuses", JSONB()))
    op.add_column("gantt_deals", sa.Column("payment_amounts", JSONB()))
    op.add_column("gantt_deals", sa.Column("payment_notes", JSONB()))


def downgrade():
    op.drop_column("gantt_deals", "payment_statuses")
    op.drop_column("gantt_deals", "payment_notes")
    op.drop_column("gantt_deals", "payment_amounts")

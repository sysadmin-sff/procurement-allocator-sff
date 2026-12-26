"""Current amoCRM responsible user of a Gantt deal."""

import sqlalchemy as sa

from alembic import op

revision = "d106dad00106"
down_revision = "c104dad00104"
branch_labels = depends_on = None


def upgrade():
    op.add_column("gantt_deals", sa.Column("responsible_user_id", sa.BigInteger(), nullable=True))


def downgrade():
    op.drop_column("gantt_deals", "responsible_user_id")

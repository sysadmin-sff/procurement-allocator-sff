"""Coalesce read-only CRM refresh requests."""

from alembic import op

revision = "f09b5e2317a8"
down_revision = "43fc12ec7692"


def upgrade():
    op.execute("""
        CREATE TABLE amo_refresh_jobs (
            lead_id bigint PRIMARY KEY,
            generation bigint NOT NULL DEFAULT 1,
            attempts integer NOT NULL DEFAULT 0,
            due_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    op.drop_table("amo_refresh_jobs")

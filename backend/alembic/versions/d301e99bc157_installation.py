"""Installation reporting and independent accounting overrides."""

from alembic import op

revision = "d301e99bc157"
down_revision = "a7c3f1d2e8b4"


def upgrade():
    op.execute("""
    CREATE TABLE installation_rows (
        id text PRIMARY KEY, source jsonb NOT NULL, edits jsonb NOT NULL DEFAULT '{}',
        version integer NOT NULL DEFAULT 1,
        active boolean NOT NULL DEFAULT true
    )
    """)
    op.execute("""
    CREATE TABLE installation_snapshots (
        year integer PRIMARY KEY, plans jsonb NOT NULL,
        imported_at timestamptz NOT NULL, unmatched integer NOT NULL
    )
    """)


def downgrade():
    op.drop_table("installation_snapshots")
    op.drop_table("installation_rows")

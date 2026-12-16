"""Create each closed month's editable accounting row once, in Florida time."""

import json
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.installation.report import closed_months

ZONE = ZoneInfo("America/New_York")


def ensure_months(db, today):
    start = db.scalar(
        text("""SELECT min(NULLIF(source->>'E','')) FROM installation_rows
        WHERE active AND coalesce(source->>'pending','false') != 'true'""")
    )
    if not start:
        # A month with no completed deals can still have expenses.
        if not db.scalar(text("SELECT EXISTS(SELECT 1 FROM installation_rows WHERE active)")):
            return
        start = (today.replace(day=1) - timedelta(days=1)).isoformat()
    entries = [
        dict(id=k, source=json.dumps(v)) for k, v in closed_months(date.fromisoformat(start), today)
    ]
    if entries:
        db.execute(
            text("""INSERT INTO installation_rows(id,source)
            VALUES (:id,CAST(:source AS jsonb)) ON CONFLICT(id) DO NOTHING"""),
            entries,
        )
        db.commit()

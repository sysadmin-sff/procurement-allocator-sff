"""Reporting tables, registered for Alembic even when the UI is disabled."""

from datetime import datetime

from sqlalchemy import DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class InstallationRow(Base):
    __tablename__ = "installation_rows"
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[dict] = mapped_column(JSONB)
    edits: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    version: Mapped[int] = mapped_column(server_default="1")
    active: Mapped[bool] = mapped_column(server_default="true")


class InstallationSnapshot(Base):
    __tablename__ = "installation_snapshots"
    year: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    plans: Mapped[list] = mapped_column(JSONB)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw_rows: Mapped[dict | None] = mapped_column(JSONB)
    unmatched: Mapped[int]

"""Restore / disaster-recovery bookkeeping (ARCH §23; acceptance criterion 12).

A DB restore is never "just resume". The documented sequence is halt → reconcile
provider state → resync cursors → rebuild scheduler state → **operator
confirmation** → resume, and criterion 12 requires the platform to *enforce* it:
while a `recovery_run` is open and unconfirmed, clearing the global halt is
refused. History is never replayed into the send queue.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

RECOVERY_STATES = ("pending", "reconciled", "resumed", "abandoned")


class RecoveryRun(Base):
    """One restore event. `steps` is an append-only list of
    `{"step": ..., "at": ..., "detail": {...}}` entries — the operator-visible
    checklist that gates resume."""

    __tablename__ = "recovery_run"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_archive: Mapped[str] = mapped_column(String(300), default="")
    state: Mapped[str] = mapped_column(
        String(20), default="pending", server_default="pending", index=True
    )
    steps: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    started_by: Mapped[str] = mapped_column(String(100))
    confirmed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    resumed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

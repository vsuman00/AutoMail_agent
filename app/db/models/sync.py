"""Phase 5 — spreadsheet domain (DATA_MODEL §5; ARCH §18; D16/D17).

DB is authoritative; the sheet is import source + export target for
platform-owned columns only. Conflicts quarantine — never silent overwrite.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CONFLICT_RESOLUTIONS = ("platform_wins", "sheet_wins", "manual")
MAPPING_STATES = ("active", "deleted", "pending_revalidation")


class SpreadsheetConnection(Base):
    """A configured Sheets link (provider connection with google_sheets scopes)."""

    __tablename__ = "spreadsheet_connection"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    provider: Mapped[str] = mapped_column(String(30), default="google_sheets")
    provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_connection.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="valid")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SpreadsheetDocument(Base):
    """One tracked sheet (ARCH §18). header_map: column letter → semantic field.
    direction_matrix: semantic field → authority (`platform_owned`, `revalidate`,
    `dnc_flag`, `sheet_owned`)."""

    __tablename__ = "spreadsheet_document"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    connection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spreadsheet_connection.id"))
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    external_id: Mapped[str] = mapped_column(String(200), unique=True)  # Sheet file id
    title: Mapped[str] = mapped_column(String(300), default="")
    sheet_tab: Mapped[str] = mapped_column(String(200), default="Sheet1")
    header_map: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    direction_matrix: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_seen_revision: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sync_state: Mapped[str] = mapped_column(String(30), default="idle")  # idle|syncing|failed
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SpreadsheetRowMapping(Base):
    """Stable sheet row ↔ platform entity binding (constraint #6: one mapping per
    document+row). `platform_version` is the optimistic concurrency token the
    platform writes to the sheet; a row whose sheet state diverges quarantines."""

    __tablename__ = "spreadsheet_row_mapping"
    __table_args__ = (
        UniqueConstraint("document_id", "external_row_id", name="uq_mapping_document_row"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spreadsheet_document.id"), index=True
    )
    external_row_id: Mapped[str] = mapped_column(String(100))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contact.id"), nullable=True, index=True
    )
    outreach_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("outreach.id"), nullable=True, index=True
    )
    platform_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    state: Mapped[str] = mapped_column(String(30), default="active", index=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_platform_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SyncCursor(Base):
    """Per-document revision cursor — the import side never rewinds."""

    __tablename__ = "sync_cursor"
    __table_args__ = (UniqueConstraint("document_id", name="uq_sync_cursor_document"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spreadsheet_document.id"))
    cursor: Mapped[str] = mapped_column(String(200), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SyncAttempt(Base):
    """Per-row write attempts — idempotency key `sheet-sync:{doc}:{row}:{version}`
    (constraint #8 pattern; ARCH §19). Failure rows carry error_class."""

    __tablename__ = "sync_attempt"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_sync_attempt_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spreadsheet_document.id"), index=True
    )
    row_mapping_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spreadsheet_row_mapping.id"), index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(300))
    result: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    error_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SyncConflict(Base):
    """Sheet/platform divergence — quarantined until a human resolves (D17).
    Never silently overwritten; resolution is audited."""

    __tablename__ = "sync_conflict"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spreadsheet_document.id"), index=True
    )
    row_mapping_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spreadsheet_row_mapping.id"), index=True
    )
    field: Mapped[str] = mapped_column(String(100))
    sheet_value: Mapped[str] = mapped_column(Text, default="")
    platform_value: Mapped[str] = mapped_column(Text, default="")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    resolution: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    resolved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

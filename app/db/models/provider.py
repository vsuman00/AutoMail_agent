"""Provider connections + inbound plumbing (DATA_MODEL §1, §4, §6; ADR-011)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CONNECTION_STATUSES = ("valid", "expired", "revoked")


class ProviderConnection(Base):
    """OAuth material reference — the refresh token itself lives in the Keychain;
    this row stores only the Keychain item name (ADR-017, ARCH §22)."""

    __tablename__ = "provider_connection"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(30))  # gmail | google_sheets
    scopes: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    refresh_token_ref: Mapped[str] = mapped_column(String(200))  # keychain item name
    status: Mapped[str] = mapped_column(String(20), default="valid")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Gmail incremental-sync cursor (ADR-011): historyId for history.list; last
    # poll time is the watermark fallback when the cursor expires.
    history_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_poll_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Settings UI (Phase): the verified account identity + last successful live check.
    # Never a credential — just the resolved address so the UI can show it without a call.
    account_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class InboundMessage(Base):
    """A fetched message that matched our outreach (unrelated inbox mail is never
    stored — privacy by design, ARCH §7 boundary 2)."""

    __tablename__ = "inbound_message"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider_message_id: Mapped[str] = mapped_column(String(200), unique=True)
    thread_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    outreach_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outreach.id"), nullable=True)
    conversation_thread_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversation_thread.id"), nullable=True
    )
    in_reply_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    from_hash: Mapped[str] = mapped_column(String(64))
    classification: Mapped[str | None] = mapped_column(String(40), nullable=True)
    classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    classification_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # O4 retention: free-text classification rationale can quote the recipient, so
    # it is redacted after the retention window (the classification itself stays).
    redacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationThread(Base):
    """Reply-match tracking (ARCH §15). Low-confidence or unmatched inbound mail
    lands here with state='paused_review' — never auto-classified, never
    auto-continued (D19)."""

    __tablename__ = "conversation_thread"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    outreach_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("outreach.id"), nullable=True, index=True
    )
    provider_thread_id: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InboxEvent(Base):
    """Dedup record for consumed external events (poll redelivery safety)."""

    __tablename__ = "inbox_event"
    __table_args__ = (UniqueConstraint("provider", "external_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

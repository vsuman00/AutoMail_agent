"""Contact domain (DATA_MODEL §2 + v2.1 amendments)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

SOURCE_TYPES = ("csv", "xlsx", "sheets", "manual")
SUPPRESSION_SCOPES = ("email", "domain")


class Company(Base):
    __tablename__ = "company"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(300))
    domain: Mapped[str | None] = mapped_column(String(253), unique=True, nullable=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Contact(Base):
    __tablename__ = "contact"
    __table_args__ = (
        CheckConstraint(f"source_type IN {SOURCE_TYPES}", name="source_allowed"),
        UniqueConstraint("user_id", "normalized_email_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    # Tenancy expand step (DATA_MODEL §12): scoped uniqueness
    # (workspace_id, normalized_email_hash) lands at the enforcement gate.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    normalized_email_hash: Mapped[str] = mapped_column(String(64), index=True)
    email_enc: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    job_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("company.id"), nullable=True)
    source_type: Mapped[str] = mapped_column(String(20))
    source_reference: Mapped[str] = mapped_column(String(500))
    source_collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    region: Mapped[str | None] = mapped_column(String(2), nullable=True)
    outreach_basis: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tz: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # v2.1: validation snapshot written at import (syntax/MX/disposable + check time)
    validation: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="imported")
    # O3 retention: PII tombstoned after the retention window. The dedup hash and
    # any suppression entry survive — deleting a contact must never resurrect it
    # as contactable (ADR-005).
    redacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ContactAttribute(Base):
    __tablename__ = "contact_attribute"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contact.id"), index=True)
    key: Mapped[str] = mapped_column(String(200))
    value_enc: Mapped[str] = mapped_column(Text)
    original_header: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SuppressionEntry(Base):
    """ADR-005: hash-only, deletion-surviving, global. Deactivation is audited."""

    __tablename__ = "suppression_entry"
    __table_args__ = (
        CheckConstraint(f"scope IN {SUPPRESSION_SCOPES}", name="suppression_scope_allowed"),
        # DATA_MODEL constraint #2: one ACTIVE suppression per email hash
        Index(
            "uq_suppression_active_email",
            "email_hash",
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    scope: Mapped[str] = mapped_column(String(10), default="email")
    reason: Mapped[str] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(50))
    created_by: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JurisdictionPolicy(Base):
    __tablename__ = "jurisdiction_policy"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    region: Mapped[str] = mapped_column(String(10), unique=True)
    allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    required_basis: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    footer_profile: Mapped[str] = mapped_column(String(30), default="blocked")
    send_window: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

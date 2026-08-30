"""Identity domain (DATA_MODEL §1): profile, claims, resumes."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CLAIM_TYPES = ("title", "employer", "date_range", "degree", "skill", "project", "achievement")
CLAIM_STATUSES = ("active", "retired", "disputed")
SCAN_STATUSES = ("pending", "clean", "infected", "scanner_error", "scanner_unavailable")


class CandidateProfile(Base):
    __tablename__ = "candidate_profile"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(200))
    headline: Mapped[str] = mapped_column(String(300), default="")
    links_allowlist: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    default_resume_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CandidateClaim(Base):
    __tablename__ = "candidate_claim"
    __table_args__ = (
        CheckConstraint(f"claim_type IN {CLAIM_TYPES}", name="claim_type_allowed"),
        CheckConstraint(f"status IN {CLAIM_STATUSES}", name="claim_status_allowed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_profile.id"), index=True)
    claim_text: Mapped[str] = mapped_column(Text)
    claim_type: Mapped[str] = mapped_column(String(20))
    hard_gated: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(200))
    source_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    verified_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ResumeAsset(Base):
    __tablename__ = "resume_asset"
    __table_args__ = (
        CheckConstraint(f"scan_status IN {SCAN_STATUSES}", name="scan_status_allowed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("user_account.id"), index=True)
    storage_path: Mapped[str] = mapped_column(String(500))
    blob_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/pdf")
    size_bytes: Mapped[int] = mapped_column(default=0)
    scan_status: Mapped[str] = mapped_column(String(20), default="pending")
    sha256: Mapped[str] = mapped_column(String(64))
    scan_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scanner_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scanner_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scan_policy_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    scan_detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResumeVersion(Base):
    __tablename__ = "resume_version"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resume_asset.id"))
    label: Mapped[str] = mapped_column(String(200))
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

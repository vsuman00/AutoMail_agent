"""Messaging domain (DATA_MODEL §4): templates, drafts, claim refs, approvals."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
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


class MessageTemplate(Base):
    __tablename__ = "message_template"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TemplateVersion(Base):
    __tablename__ = "template_version"
    __table_args__ = (UniqueConstraint("template_id", "version_no"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("message_template.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    subject_tpl: Mapped[str] = mapped_column(Text)
    body_tpl: Mapped[str] = mapped_column(Text)
    footer_variant: Mapped[str] = mapped_column(String(30), default="can_spam")
    lint_status: Mapped[str] = mapped_column(String(60), default="pending")
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageDraft(Base):
    """Immutable (ADR-004). Corrections create a new row."""

    __tablename__ = "message_draft"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    outreach_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("outreach.id"), index=True)
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    stage: Mapped[str] = mapped_column(String(20), default="initial")
    subject_enc: Mapped[str] = mapped_column(Text)
    body_enc: Mapped[str] = mapped_column(Text)
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    attachment_mode: Mapped[str] = mapped_column(String(20), default="none")
    attachment_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    origin: Mapped[str] = mapped_column(String(20), default="deterministic")
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_run.id"), nullable=True
    )  # full LLM provenance when origin='agent'
    qa_status: Mapped[str] = mapped_column(String(60), default="pending")
    warnings: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DraftClaimReference(Base):
    __tablename__ = "draft_claim_reference"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("message_draft.id"), index=True)
    claim_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidate_claim.id"))
    span_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    """Immutable. Binds content_hash; expires (default 14 days)."""

    __tablename__ = "approval"
    __table_args__ = (UniqueConstraint("draft_id", name="uq_approval_draft"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("message_draft.id"), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(20))
    decided_by: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

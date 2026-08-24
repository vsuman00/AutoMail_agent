"""Campaign domain (DATA_MODEL §3)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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


class Campaign(Base):
    __tablename__ = "campaign"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Tenancy expand step (DATA_MODEL §12).
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(40), default="DRAFT")
    template_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("template_version.id"))
    sending_identity_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sending_identity.id"))
    # follow-up authorization (ARCH §11.3): deterministic template + delay + count
    followup_template_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("template_version.id"), nullable=True
    )
    followup_delay_days: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    max_followups: Mapped[int] = mapped_column(Integer, default=1)
    daily_cap: Mapped[int] = mapped_column(Integer, default=5)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    policy_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CampaignContact(Base):
    __tablename__ = "campaign_contact"
    __table_args__ = (UniqueConstraint("campaign_id", "contact_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaign.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contact.id"), index=True)
    eligibility: Mapped[str] = mapped_column(String(60), default="pending")
    policy_decision_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CampaignMembershipSnapshot(Base):
    __tablename__ = "campaign_membership_snapshot"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaign.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contact.id"))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


BATCH_ATTACHMENT_MODES = ("none", "attachment", "allowlisted_link")
BATCH_STATES = ("open", "sealed", "cancelled")


class CampaignBatch(Base):
    """Explicit recipient batch (DATA_MODEL §3/§10.6; Phase 3).

    A batch snapshots exactly the contacts an operator selected — creating or
    running a batch NEVER implicitly includes every campaign contact. Policy
    inputs (attachment mode, daily cap, follow-up policy) are frozen on the
    batch so review/approval binds to what actually sends.
    """

    __tablename__ = "campaign_batch"
    __table_args__ = (
        CheckConstraint(f"attachment_mode IN {BATCH_ATTACHMENT_MODES}", name="batch_mode_allowed"),
        CheckConstraint(f"state IN {BATCH_STATES}", name="batch_state_allowed"),
        UniqueConstraint("campaign_id", "batch_no", name="uq_campaign_batch_no"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspace.id"), nullable=True, index=True
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaign.id"), index=True)
    batch_no: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default="sealed", server_default="sealed")
    attachment_mode: Mapped[str] = mapped_column(String(20), default="none")
    resume_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resume_version.id"), nullable=True
    )
    daily_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Frozen follow-up/research policy for this batch (campaign defaults if unset).
    policy_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    selection_note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CampaignBatchContact(Base):
    """Immutable membership of a batch: selected count == these rows (Gate 3)."""

    __tablename__ = "campaign_batch_contact"
    __table_args__ = (UniqueConstraint("batch_id", "contact_id", name="uq_batch_contact"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaign_batch.id"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contact.id"), index=True)
    campaign_contact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaign_contact.id"), nullable=True
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

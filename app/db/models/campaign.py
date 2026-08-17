"""Campaign domain (DATA_MODEL §3)."""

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


class Campaign(Base):
    __tablename__ = "campaign"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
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

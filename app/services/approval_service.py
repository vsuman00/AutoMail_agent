"""Human approval service (ADR-004): hash-bound, expiring, double-click safe."""

import uuid
from datetime import timedelta
from typing import cast

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import Approval, FollowupSchedule, MessageDraft, Outreach
from app.domain import audit
from app.domain.states import FollowupState, OutreachState
from app.services.drafting_service import MAX_DRAFTS_PER_OUTREACH

APPROVAL_TTL = timedelta(days=14)


class ApprovalError(RuntimeError):
    pass


async def decide(
    session: AsyncSession,
    *,
    draft: MessageDraft,
    outreach: Outreach,
    decision: str,  # "approved" | "rejected"
    decided_by: str,
    clock: Clock,
    note: str | None = None,
) -> Approval:
    existing = await session.scalar(select(Approval).where(Approval.draft_id == draft.id))
    if existing is not None:
        if existing.decision != decision:
            raise ApprovalError("approval_conflict")
        return existing  # repeated identical decision is an idempotent no-op

    is_followup = draft.stage == "followup_1"
    expected_state = (
        OutreachState.FOLLOWUP_READY_FOR_REVIEW if is_followup else OutreachState.READY_FOR_REVIEW
    )
    if outreach.state != expected_state:
        raise ApprovalError(f"outreach not reviewable in state {outreach.state}")
    followup = (
        await session.scalar(
            select(FollowupSchedule).where(
                FollowupSchedule.outreach_id == outreach.id,
                FollowupSchedule.stage == draft.stage,
            )
        )
        if is_followup
        else None
    )
    if is_followup and (
        followup is None or followup.state not in (FollowupState.DUE, FollowupState.CLAIMED)
    ):
        raise ApprovalError("followup_no_longer_pending")

    approval_id = uuid.uuid4()
    expires_at = clock.now() + APPROVAL_TTL
    result = await session.execute(
        pg_insert(Approval)
        .values(
            id=approval_id,
            draft_id=draft.id,
            content_hash=draft.content_hash,
            decision=decision,
            decided_by=decided_by,
            expires_at=expires_at,
            note=note,
        )
        .on_conflict_do_nothing(index_elements=["draft_id"])
        .returning(Approval.id)
    )
    inserted = result.scalar_one_or_none()
    if inserted is None:
        existing = await session.scalar(select(Approval).where(Approval.draft_id == draft.id))
        if existing is None:
            raise ApprovalError("approval_conflict")
        if existing.decision != decision:
            raise ApprovalError("approval_conflict")
        return cast(Approval, existing)

    approval = await session.get(Approval, approval_id)
    assert approval is not None
    # The insert above is the race-safe ownership decision. Only its winner
    # transitions the outreach and emits the approval audit event.
    if is_followup:
        if decision == "approved":
            outreach.state = OutreachState.FOLLOWUP_APPROVED
        else:
            assert followup is not None
            followup.state = FollowupState.CANCELLED_MANUAL
            followup.claimed_by = None
            followup.lease_expires_at = None
            outreach.state = OutreachState.PROVIDER_ACCEPTED
    else:
        outreach.state = (
            OutreachState.APPROVED if decision == "approved" else OutreachState.REJECTED
        )
    await audit.record(
        session,
        actor=decided_by,
        action=f"draft.{decision}",
        entity_type="message_draft",
        entity_id=draft.id,
        correlation={"outreach_id": str(outreach.id)},
        detail={"content_hash": draft.content_hash, "expires_at": approval.expires_at.isoformat()},
    )
    return approval


async def drafts_count(session: AsyncSession, outreach: Outreach) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(MessageDraft)
            .where(MessageDraft.outreach_id == outreach.id)
        )
        or 0
    )


async def can_regenerate(session: AsyncSession, outreach: Outreach) -> bool:
    """ARCH §11.2: REJECTED → DRAFTING allowed up to the cap, then review."""
    return (
        outreach.state == OutreachState.REJECTED
        and await drafts_count(session, outreach) < MAX_DRAFTS_PER_OUTREACH
    )

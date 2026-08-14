"""Human approval service (ADR-004): hash-bound, expiring, double-click safe."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import Approval, MessageDraft, Outreach
from app.domain import audit
from app.domain.states import OutreachState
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
    if outreach.state != OutreachState.READY_FOR_REVIEW:
        raise ApprovalError(f"outreach not reviewable in state {outreach.state}")
    existing = await session.scalar(select(Approval).where(Approval.draft_id == draft.id))
    if existing is not None:
        return existing  # double-click / duplicate submit is a no-op

    approval = Approval(
        draft_id=draft.id,
        content_hash=draft.content_hash,  # binds the exact approved content
        decision=decision,
        decided_by=decided_by,
        expires_at=clock.now() + APPROVAL_TTL,
        note=note,
    )
    session.add(approval)
    outreach.state = OutreachState.APPROVED if decision == "approved" else OutreachState.REJECTED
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

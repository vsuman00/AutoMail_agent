"""Follow-up planning (ARCH §11.3): schedule on accepted, promote due, cancel
on reply/DSN/unsubscribe, final preflight before send."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    Campaign,
    CampaignContact,
    Contact,
    FollowupSchedule,
    Job,
    Outreach,
    SendingIdentity,
)
from app.domain import audit, safety, scheduler
from app.domain.states import FollowupState, OutreachState


class FollowupError(RuntimeError):
    pass


IMPLEMENTED_STAGES = frozenset({"followup_1"})


async def enqueue_approved_job(
    session: AsyncSession,
    *,
    outreach_id: uuid.UUID,
    stage: str,
    draft_id: uuid.UUID,
    run_at: datetime,
) -> None:
    """Queue exactly one send attempt for an approved, reviewed follow-up draft."""
    if stage not in IMPLEMENTED_STAGES:
        raise FollowupError(f"unsupported_stage:{stage}")
    await session.execute(
        pg_insert(Job)
        .values(
            queue="followup",
            payload={
                "outreach_id": str(outreach_id),
                "stage": stage,
                "draft_id": str(draft_id),
            },
            idempotency_key=f"job:followup:{outreach_id}:{stage}:draft:{draft_id}",
            correlation_id=outreach_id,
            run_at=run_at,
            visible_at=run_at,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )


async def schedule_followup(
    session: AsyncSession,
    *,
    outreach: Outreach,
    campaign: Campaign,
    contact: Contact,
    clock: Clock,
) -> FollowupSchedule | None:
    """Create the follow-up plan after the initial send is accepted."""
    if campaign.max_followups < 1:
        return None
    if campaign.followup_template_version_id is None:
        return None  # campaign not authorized for follow-ups
    tz = scheduler.resolve_tz(contact.tz, contact.region)
    due = scheduler.add_business_days(
        clock.now(), campaign.followup_delay_days, tz, scheduler.DEFAULT_TARGET_HOUR
    )
    schedule = FollowupSchedule(
        outreach_id=outreach.id, stage="followup_1", state=FollowupState.PLANNED, due_at=due
    )
    session.add(schedule)
    return schedule


async def promote_due(session: AsyncSession, clock: Clock, *, limit: int = 100) -> int:
    """PLANNED → DUE for every schedule whose time has come."""
    rows = (
        (
            await session.execute(
                select(FollowupSchedule)
                .where(
                    FollowupSchedule.state == FollowupState.PLANNED,
                    FollowupSchedule.due_at <= clock.now(),
                )
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.state = FollowupState.DUE
    return len(rows)


async def cancel_all(
    session: AsyncSession, outreach_id: uuid.UUID, new_state: FollowupState, actor: str
) -> int:
    """Cancel pending follow-ups when reply/bounce/unsubscribe/manual stop occurs."""
    rows = (
        (
            await session.execute(
                select(FollowupSchedule).where(
                    FollowupSchedule.outreach_id == outreach_id,
                    FollowupSchedule.state.in_(
                        [FollowupState.PLANNED, FollowupState.DUE, FollowupState.CLAIMED]
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.state = new_state
        row.claimed_by = None
        row.lease_expires_at = None
        await audit.record(
            session,
            actor=actor,
            action=f"followup.cancelled_{new_state.value.lower()}",
            entity_type="followup_schedule",
            entity_id=row.id,
            correlation={"outreach_id": str(outreach_id)},
        )
    return len(rows)


async def active_followup(session: AsyncSession, outreach_id: uuid.UUID) -> FollowupSchedule | None:
    result: FollowupSchedule | None = await session.scalar(
        select(FollowupSchedule).where(
            FollowupSchedule.outreach_id == outreach_id,
            FollowupSchedule.state.in_([FollowupState.DUE, FollowupState.CLAIMED]),
        )
    )
    return result


# Outreach terminal states ⇒ follow-up can never run; cancel reason per ARCH §11.3
_TERMINAL_CANCEL: dict[str, FollowupState] = {
    OutreachState.REPLIED: FollowupState.CANCELLED_REPLY,
    OutreachState.BOUNCED: FollowupState.CANCELLED_BOUNCE,
    OutreachState.DO_NOT_CONTACT: FollowupState.CANCELLED_UNSUBSCRIBE,
    OutreachState.SUPPRESSED: FollowupState.CANCELLED_POLICY,
    OutreachState.CANCELLED: FollowupState.CANCELLED_MANUAL,
    OutreachState.PROVIDER_REJECTED: FollowupState.CANCELLED_POLICY,
    OutreachState.COMPLETED_NO_REPLY: FollowupState.CANCELLED_POLICY,
}


async def triage_due(session: AsyncSession, clock: Clock) -> list[FollowupSchedule]:
    """Evaluate every DUE schedule and return only those sendable right now.

    Plan Phase 3: "overdue-after-pause = reschedule to next allowed window, never
    burst." A schedule whose outreach is terminal is cancelled (safety net for the
    inbound-worker race); one blocked by a paused campaign / halted controls /
    unhealthy identity is deferred into the next recipient-local business window
    (state back to PLANNED, `due_at` advanced). The gate re-checks everything
    inside its transaction regardless (defense in depth, ADR-013).
    """
    due = (
        (
            await session.execute(
                select(FollowupSchedule).where(FollowupSchedule.state == FollowupState.DUE)
            )
        )
        .scalars()
        .all()
    )
    sendable: list[FollowupSchedule] = []
    for schedule in due:
        outreach = await session.get(Outreach, schedule.outreach_id)
        if outreach is None:
            schedule.state = FollowupState.CANCELLED_POLICY
            await audit.record(
                session,
                actor="system:worker:scheduler",
                action="followup.cancelled_policy",
                entity_type="followup_schedule",
                entity_id=schedule.id,
                correlation={"outreach_id": str(schedule.outreach_id)},
                detail={"reason": "outreach_missing"},
            )
            continue

        cancel_state = _TERMINAL_CANCEL.get(outreach.state)
        if cancel_state is not None:
            schedule.state = cancel_state
            await audit.record(
                session,
                actor="system:worker:scheduler",
                action=f"followup.cancelled_{cancel_state.value.lower()}",
                entity_type="followup_schedule",
                entity_id=schedule.id,
                correlation={"outreach_id": str(outreach.id)},
                detail={"reason": f"outreach_{outreach.state}"},
            )
            continue

        member = await session.get(CampaignContact, outreach.campaign_contact_id)
        campaign = await session.get(Campaign, member.campaign_id) if member else None
        identity = (
            await session.get(SendingIdentity, campaign.sending_identity_id) if campaign else None
        )
        contact = await session.get(Contact, member.contact_id) if member else None
        if member is None or campaign is None or identity is None or contact is None:
            schedule.state = FollowupState.CANCELLED_POLICY
            await audit.record(
                session,
                actor="system:worker:scheduler",
                action="followup.cancelled_policy",
                entity_type="followup_schedule",
                entity_id=schedule.id,
                correlation={"outreach_id": str(outreach.id)},
                detail={"reason": "broken_reference_chain"},
            )
            continue

        # Terminal campaign states ⇒ the follow-up can never run: cancel outright.
        if campaign.state in {"CANCELLED", "COMPLETED", "FAILED_REQUIRING_REVIEW"}:
            schedule.state = FollowupState.CANCELLED_POLICY
            await audit.record(
                session,
                actor="system:worker:scheduler",
                action="followup.cancelled_policy",
                entity_type="followup_schedule",
                entity_id=schedule.id,
                correlation={"outreach_id": str(outreach.id)},
                detail={"reason": f"campaign_{campaign.state}"},
            )
            continue

        # PAUSED / not-yet-RUNNING campaign, or an unhealthy/halted identity, is a
        # *temporary* block: reschedule into the next allowed window, never burst.
        blocked = (
            campaign.state != "RUNNING"
            or identity.health != "healthy"
            or bool(
                await safety.halted_scopes(
                    session, identity_id=identity.id, campaign_id=campaign.id
                )
            )
        )
        if blocked:
            await defer_to_next_window(session, schedule=schedule, contact=contact, clock=clock)
            continue
        sendable.append(schedule)
    return sendable


async def defer_by_business_days(
    session: AsyncSession,
    *,
    outreach_id: uuid.UUID,
    days: int,
    contact: Contact,
    clock: Clock,
    reason: str = "out_of_office",
) -> int:
    """OOO handling (D18): push every pending follow-up out `days` business days.
    The follow-up is preserved, not cancelled; the thread stays paused_review."""
    tz = scheduler.resolve_tz(contact.tz, contact.region)
    new_due = scheduler.add_business_days(clock.now(), days, tz, scheduler.DEFAULT_TARGET_HOUR)
    rows = (
        (
            await session.execute(
                select(FollowupSchedule).where(
                    FollowupSchedule.outreach_id == outreach_id,
                    FollowupSchedule.state.in_(
                        [FollowupState.PLANNED, FollowupState.DUE, FollowupState.CLAIMED]
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        row.state = FollowupState.PLANNED
        row.due_at = new_due
        row.claimed_by = None
        row.lease_expires_at = None
        await audit.record(
            session,
            actor="system:worker:inbound",
            action="followup.deferred_ooo",
            entity_type="followup_schedule",
            entity_id=row.id,
            correlation={"outreach_id": str(outreach_id)},
            detail={"reason": reason, "next_due_at": row.due_at.isoformat()},
        )
    return len(rows)


async def has_planned(session: AsyncSession, outreach_id: uuid.UUID) -> bool:
    return (
        await session.scalar(
            select(FollowupSchedule.id).where(
                FollowupSchedule.outreach_id == outreach_id,
                FollowupSchedule.state == FollowupState.PLANNED,
            )
        )
        is not None
    )


async def defer_to_next_window(
    session: AsyncSession,
    *,
    schedule: FollowupSchedule,
    contact: Contact,
    clock: Clock,
    actor: str = "system:worker:scheduler",
    reason: str = "blocked",
) -> None:
    """Move a blocked follow-up back to PLANNED at the next recipient-local
    business window. The catch-up policy never bursts (ARCH §23; plan Phase 3)."""
    tz = scheduler.resolve_tz(contact.tz, contact.region)
    schedule.state = FollowupState.PLANNED
    schedule.due_at = scheduler.next_business_hour(
        clock.now(), tz, scheduler.DEFAULT_TARGET_HOUR, 18
    )
    await audit.record(
        session,
        actor=actor,
        action="followup.deferred",
        entity_type="followup_schedule",
        entity_id=schedule.id,
        correlation={"outreach_id": str(schedule.outreach_id)},
        detail={"reason": reason, "next_due_at": schedule.due_at.isoformat()},
    )

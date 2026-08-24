"""Provider reconciliation (ADR-007): resolves PROVIDER_OUTCOME_UNKNOWN by
searching the Sent folder for our stable Message-ID. A retry is permitted only
when the provider confirms nothing was accepted.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    Campaign,
    CampaignContact,
    Contact,
    DeliveryEvent,
    FollowupSchedule,
    Job,
    Outreach,
    SendAttempt,
)
from app.domain import audit
from app.domain.states import FollowupState, OutreachState
from app.providers.base import InboundProvider
from app.services import followup_service


async def reconcile_once(
    session: AsyncSession,
    *,
    provider: InboundProvider,
    job: Job,
    clock: Clock,
) -> str:
    """Resolve one unknown outcome. Returns 'accepted' | 'not_found_retry' |
    'not_found_rejected' | 'skipped'."""
    outreach_id = uuid.UUID(job.payload["outreach_id"])
    attempt_id = uuid.UUID(job.payload["attempt_id"])
    outreach = await session.scalar(
        select(Outreach).where(Outreach.id == outreach_id).with_for_update()
    )
    attempt = await session.get(SendAttempt, attempt_id)
    if outreach is None or attempt is None:
        return "skipped"
    if outreach.state != OutreachState.PROVIDER_OUTCOME_UNKNOWN:
        return "skipped"  # already resolved by another path

    found = await provider.find_sent(outreach.rfc_message_id)
    if found:
        attempt.result = "accepted"
        attempt.provider_request_id = found
        outreach.state = OutreachState.PROVIDER_ACCEPTED
        outreach.provider_message_id = found
        if attempt.stage == "initial":
            member = await session.get(CampaignContact, outreach.campaign_contact_id)
            campaign = await session.get(Campaign, member.campaign_id) if member else None
            contact = await session.get(Contact, member.contact_id) if member else None
            if campaign is not None and contact is not None:
                existing_followup = await session.scalar(
                    select(FollowupSchedule).where(
                        FollowupSchedule.outreach_id == outreach.id,
                        FollowupSchedule.stage == "followup_1",
                    )
                )
                if existing_followup is None:
                    await followup_service.schedule_followup(
                        session, outreach=outreach, campaign=campaign, contact=contact, clock=clock
                    )
        elif attempt.stage == "followup_1":
            followup = await session.scalar(
                select(FollowupSchedule).where(
                    FollowupSchedule.outreach_id == outreach.id,
                    FollowupSchedule.stage == "followup_1",
                )
            )
            if followup is not None and followup.state != FollowupState.SENT:
                followup.state = FollowupState.SENT
                followup.claimed_by = None
                followup.lease_expires_at = None
                outreach.followup_count += 1
        session.add(
            DeliveryEvent(
                outreach_id=outreach.id,
                kind="accepted",
                provider=provider.name,
                external_key=found,
            )
        )
        await audit.record(
            session,
            actor="system:worker:reconcile",
            action="reconcile.accepted",
            entity_type="outreach",
            entity_id=outreach.id,
            detail={"provider_message_id": found, "attempt_id": str(attempt.id)},
        )
        return "accepted"

    if job.attempts >= job.max_attempts:
        # Provider confirms nothing accepted after all retries → safe ground truth
        attempt.result = "rejected"
        attempt.error_class = "reconcile_not_found"
        outreach.state = OutreachState.PROVIDER_REJECTED
        if attempt.stage == "followup_1":
            followup = await session.scalar(
                select(FollowupSchedule).where(
                    FollowupSchedule.outreach_id == outreach.id,
                    FollowupSchedule.stage == "followup_1",
                )
            )
            if followup is not None:
                followup.state = FollowupState.CANCELLED_POLICY
                followup.claimed_by = None
                followup.lease_expires_at = None
        await audit.record(
            session,
            actor="system:worker:reconcile",
            action="reconcile.not_found",
            entity_type="outreach",
            entity_id=outreach.id,
            detail={"attempt_id": str(attempt.id), "attempts": job.attempts},
        )
        return "not_found_rejected"
    return "not_found_retry"  # runner will retry with backoff

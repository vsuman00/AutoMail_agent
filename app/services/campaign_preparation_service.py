"""Durable preparation of one sealed campaign batch.

Preparation is deliberately split into one queue job per eligible outreach.
That gives the operation resource a truthful progress boundary and makes a
worker restart safe: each job either commits one complete draft or commits
nothing for that outreach.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.config import Settings
from app.core.crypto import get_fernet
from app.db.models import (
    Campaign,
    CampaignBatch,
    CampaignBatchContact,
    CampaignContact,
    CandidateClaim,
    CandidateProfile,
    Company,
    Contact,
    Job,
    Operation,
    Outreach,
    SendingIdentity,
    TemplateVersion,
)
from app.services import drafting_service, operation_service

PREPARATION_QUEUE = "campaign_prepare"
PREPARATION_OPERATION_TYPE = "campaign.prepare"


async def enqueue_batch_jobs(
    session: AsyncSession,
    *,
    campaign: Campaign,
    batch: CampaignBatch,
    operation: Operation,
    outreach_ids: list[uuid.UUID],
    clock: Clock,
) -> int:
    """Enqueue exactly the supplied outreaches for one preparation operation."""
    now = clock.now()
    created = 0
    for outreach_id in outreach_ids:
        result = await session.execute(
            pg_insert(Job)
            .values(
                workspace_id=operation.workspace_id,
                queue=PREPARATION_QUEUE,
                payload={
                    "operation_id": str(operation.id),
                    "campaign_id": str(campaign.id),
                    "batch_id": str(batch.id),
                    "outreach_id": str(outreach_id),
                },
                idempotency_key=f"job:campaign_prepare:{operation.id}:{outreach_id}",
                correlation_id=outreach_id,
                run_at=now,
                visible_at=now,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        created += int(getattr(result, "rowcount", 0) or 0)
    return created


async def batch_outreach_ids(
    session: AsyncSession, *, campaign: Campaign, batch: CampaignBatch
) -> list[uuid.UUID]:
    """Return unresolved outreaches in the immutable batch."""
    rows = await session.scalars(
        select(Outreach.id)
        .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
        .join(CampaignBatchContact, CampaignBatchContact.campaign_contact_id == CampaignContact.id)
        .where(
            CampaignBatchContact.batch_id == batch.id,
            CampaignContact.campaign_id == campaign.id,
            CampaignContact.eligibility == "eligible",
            Outreach.state.in_(["DRAFTING", "REJECTED"]),
        )
        .order_by(Outreach.id)
    )
    return list(rows.all())


async def all_batch_outreach_ids(
    session: AsyncSession, *, campaign: Campaign, batch: CampaignBatch
) -> list[uuid.UUID]:
    """Return all outreaches belonging to the immutable batch."""
    rows = await session.scalars(
        select(Outreach.id)
        .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
        .join(CampaignBatchContact, CampaignBatchContact.campaign_contact_id == CampaignContact.id)
        .where(
            CampaignBatchContact.batch_id == batch.id,
            CampaignContact.campaign_id == campaign.id,
            CampaignContact.eligibility == "eligible",
        )
        .order_by(Outreach.id)
    )
    return list(rows.all())


async def prepare_one(
    session: AsyncSession,
    *,
    job: Job,
    settings: Settings,
    clock: Clock,
) -> None:
    """Prepare one outreach and advance its durable operation."""
    operation = await session.get(Operation, uuid.UUID(job.payload["operation_id"]))
    if operation is None or operation.state in operation_service.TERMINAL_STATES:
        return

    await operation_service.start_operation(session, operation, step="drafting")
    campaign = await session.get(Campaign, uuid.UUID(job.payload["campaign_id"]))
    outreach = await session.get(Outreach, uuid.UUID(job.payload["outreach_id"]))
    if campaign is None or outreach is None:
        await operation_service.fail_operation(
            session, operation, error_code="campaign.prepare_missing", now=clock.now()
        )
        return

    if outreach.state not in ("DRAFTING", "REJECTED"):
        await _record_progress(
            session,
            operation,
            batch_id=uuid.UUID(job.payload["batch_id"]),
            clock=clock,
        )
        return

    try:
        await _draft_context(
            session,
            campaign=campaign,
            outreach=outreach,
            settings=settings,
            clock=clock,
        )
    except Exception:
        await operation_service.fail_operation(
            session, operation, error_code="campaign.prepare_failed", now=clock.now()
        )
        # The operation is terminal and the runner will dead-letter this job
        # using a stable code. A retry is explicit through the operation API.
        from app.workers.runner import PermanentJobError

        raise PermanentJobError("campaign_prepare_failed") from None

    await _record_progress(
        session,
        operation,
        batch_id=uuid.UUID(job.payload["batch_id"]),
        clock=clock,
    )


async def _record_progress(
    session: AsyncSession, operation: Operation, *, batch_id: uuid.UUID, clock: Clock
) -> None:
    """Count committed ready/review outreaches while holding the operation row."""
    locked = await session.scalar(
        select(Operation).where(Operation.id == operation.id).with_for_update()
    )
    if locked is None or locked.state in operation_service.TERMINAL_STATES:
        return
    done = await session.scalar(
        select(func.count(Outreach.id))
        .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
        .join(CampaignBatchContact, CampaignBatchContact.campaign_contact_id == CampaignContact.id)
        .where(
            CampaignBatchContact.batch_id == batch_id,
            Outreach.state == "READY_FOR_REVIEW",
        )
    )
    await operation_service.report_progress(
        session,
        locked,
        done=int(done or 0),
        step="drafting",
    )
    if locked.progress_total is not None and locked.progress_done >= locked.progress_total:
        await operation_service.complete_operation(session, locked, now=clock.now())


async def create_retry_operation(
    session: AsyncSession,
    *,
    operation: Operation,
    campaign: Campaign,
    batch: CampaignBatch,
    context: Any,
    clock: Clock,
) -> tuple[Operation, bool]:
    """Create an idempotent retry for unresolved outreaches in a failed prepare."""
    if operation.op_type != PREPARATION_OPERATION_TYPE or operation.state != "failed":
        raise ValueError("operation_not_retryable")
    outreach_ids = await batch_outreach_ids(session, campaign=campaign, batch=batch)
    all_outreach_ids = await all_batch_outreach_ids(session, campaign=campaign, batch=batch)
    detail: dict[str, Any] = {
        "campaign_id": str(campaign.id),
        "batch_id": str(batch.id),
        "selected_count": int((batch.policy_snapshot or {}).get("selected_count", 0)),
        "retry_of": str(operation.id),
    }
    retry, created = await operation_service.create_operation(
        session,
        context=context,
        op_type=PREPARATION_OPERATION_TYPE,
        idempotency_key=f"{operation.id}:retry",
        target_type="campaign_batch",
        target_id=batch.id,
        progress_total=len(all_outreach_ids),
        actor=operation.requester_actor,
        detail=detail,
        clock=clock,
    )
    if created:
        await enqueue_batch_jobs(
            session,
            campaign=campaign,
            batch=batch,
            operation=retry,
            outreach_ids=outreach_ids,
            clock=clock,
        )
        if not outreach_ids:
            await operation_service.report_progress(
                session, retry, done=len(all_outreach_ids), step="drafting"
            )
            await operation_service.complete_operation(session, retry, now=clock.now())
    return retry, created


async def _draft_context(
    session: AsyncSession,
    *,
    campaign: Campaign,
    outreach: Outreach,
    settings: Settings,
    clock: Clock,
) -> None:
    """Load the fixed campaign context and generate one draft."""
    member = await session.get(CampaignContact, outreach.campaign_contact_id)
    contact = await session.get(Contact, member.contact_id) if member else None
    identity = await session.get(SendingIdentity, campaign.sending_identity_id)
    profile = await session.scalar(select(CandidateProfile).limit(1))
    template_version = await session.get(TemplateVersion, campaign.template_version_id)
    if (
        member is None
        or contact is None
        or identity is None
        or profile is None
        or template_version is None
    ):
        raise RuntimeError("campaign_prepare_context_missing")
    company = await session.get(Company, contact.company_id) if contact.company_id else None
    claims = list(
        (
            await session.execute(
                select(CandidateClaim).where(
                    CandidateClaim.status == "active",
                    CandidateClaim.verified_by_user.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    gateway = None
    if settings.llm_mode != "off":
        from app.agents.gateway import Gateway, ProviderNotConfigured, provider_for

        try:
            gateway = Gateway(provider=provider_for(settings), settings=settings, clock=clock)
        except ProviderNotConfigured:
            gateway = None
    await drafting_service.generate_draft(
        session,
        outreach=outreach,
        campaign=campaign,
        contact=contact,
        company_name=company.name if company else "",
        identity=identity,
        profile=profile,
        claims=claims,
        template_version=template_version,
        fernet=get_fernet(env=settings.env),
        clock=clock,
        actor="system:campaign_prepare",
        settings=settings,
        gateway=gateway,
    )

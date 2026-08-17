"""Queue handlers. Each is idempotent (ADR-006) and classifies its own errors."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import SystemClock
from app.core.config import Settings
from app.core.crypto import decrypt_str, get_fernet, get_pepper
from app.db.models import Job, ProviderConnection
from app.providers.base import EmailProvider, InboundProvider
from app.providers.fake import FakeProvider
from app.services import followup_service, inbound_service, reconcile_service, send_orchestrator
from app.workers.runner import PermanentJobError

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


async def handle_send(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    provider: EmailProvider | None = None,
) -> None:
    outreach_id = uuid.UUID(job.payload["outreach_id"])
    provider = provider or FakeProvider()
    fernet = get_fernet(env=settings.env)
    allowlist = frozenset(settings.staging_allowlist) if settings.env == "staging" else None
    try:
        await send_orchestrator.execute_send(
            session,
            outreach_id=outreach_id,
            provider=provider,
            fernet=fernet,
            clock=SystemClock(),
            recipient_allowlist=allowlist,
        )
    except (send_orchestrator.GateError, send_orchestrator.UnknownOutcomeError) as exc:
        raise PermanentJobError(str(exc)) from exc
    # RateLimitExceeded propagates: the runner requeues per Retry-After / next window.


async def handle_inbound(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    provider: InboundProvider,
) -> None:
    connection = await session.scalar(
        select(ProviderConnection).where(ProviderConnection.provider == provider.name)
    )
    if connection is None:
        raise PermanentJobError("provider_connection_missing")
    await inbound_service.poll_once(
        session,
        provider=provider,
        connection=connection,
        pepper=get_pepper(env=settings.env),
        fernet=get_fernet(env=settings.env),
        clock=SystemClock(),
    )


async def handle_reconcile(
    session: AsyncSession,
    job: Job,
    *,
    provider: InboundProvider,
) -> None:
    outcome = await reconcile_service.reconcile_once(
        session, provider=provider, job=job, clock=SystemClock()
    )
    if outcome == "not_found_retry":
        raise RuntimeError("reconcile_pending")  # transient → backoff retry


async def handle_scheduler(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    send_provider: EmailProvider,
) -> None:
    """Follow-up beat (ARCH §11.3): promote PLANNED→DUE, triage each DUE schedule
    (terminal ⇒ cancel, blocked ⇒ defer to next business window — never burst),
    then enqueue one "followup" job per sendable schedule. The job idempotency key
    makes repeated scheduler ticks safe (ADR-006) — a schedule never spawns two
    send jobs. Finally, self-enqueue the next hourly beat."""
    clock = SystemClock()
    await followup_service.promote_due(session, clock)
    now = clock.now()
    due = await followup_service.triage_due(session, clock)
    for schedule in due:
        await session.execute(
            pg_insert(Job)
            .values(
                queue="followup",
                payload={"outreach_id": str(schedule.outreach_id), "stage": schedule.stage},
                idempotency_key=f"job:followup:{schedule.outreach_id}:{schedule.stage}",
                correlation_id=schedule.outreach_id,
                run_at=now,
                visible_at=now,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )

    # Self-re-enqueue: next beat at the top of the next hour. Keyed by that bucket so
    # concurrent/duplicate tickers can't create two future beats (ADR-006).
    next_hour = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    await session.execute(
        pg_insert(Job)
        .values(
            queue="scheduler",
            payload={"beat": True},
            idempotency_key=f"job:scheduler:beat:{next_hour.isoformat()}",
            run_at=next_hour,
            visible_at=next_hour,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )


async def handle_draft_qa(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
) -> None:
    """Deterministic QA re-check for a draft (plan Phase 4 §2.5). Runs the full
    rule set over the decrypted draft and persists the verdict (never approves —
    the verdict is advisory to the send gate and the human reviewer). The send
    gate refuses `rejected:*` drafts regardless (ARCH §11.2)."""
    from app.agents.qa import check_draft_rules
    from app.db.models import (
        Campaign,
        CampaignContact,
        CandidateClaim,
        CandidateProfile,
        Company,
        Contact,
        DraftClaimReference,
        MessageDraft,
        Outreach,
        SendingIdentity,
    )
    from app.domain import audit

    draft = await session.get(MessageDraft, uuid.UUID(job.payload["draft_id"]))
    if draft is None:
        return  # draft deleted — nothing to QA
    outreach = await session.get(Outreach, draft.outreach_id)
    member = await session.get(CampaignContact, outreach.campaign_contact_id) if outreach else None
    contact = await session.get(Contact, member.contact_id) if member else None
    if outreach is None or contact is None:
        return
    campaign = (
        await session.get(Campaign, uuid.UUID(job.payload["campaign_id"]))
        if job.payload.get("campaign_id")
        else None
    )
    identity = (
        await session.get(SendingIdentity, campaign.sending_identity_id) if campaign else None
    )
    profile = await session.scalar(select(CandidateProfile).limit(1))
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
    ref_ids = (
        (
            await session.execute(
                select(DraftClaimReference.claim_id).where(DraftClaimReference.draft_id == draft.id)
            )
        )
        .scalars()
        .all()
    )
    fernet = get_fernet(env=settings.env)
    sender_address = (
        decrypt_str(fernet, identity.physical_postal_address_enc or "") if identity else ""
    )
    check = check_draft_rules(
        subject=decrypt_str(fernet, draft.subject_enc),
        body=decrypt_str(fernet, draft.body_enc),
        contact=contact,
        company_name=company.name if company else "",
        claims=claims,
        claims_used_ids=[str(c) for c in ref_ids],
        links_allowlist=list(profile.links_allowlist or []) if profile else [],
        sender_address=sender_address,
    )
    if check.status != draft.qa_status or list(check.warnings) != list(draft.warnings):
        draft.qa_status = check.status
        draft.warnings = list(check.warnings)
        await audit.record(
            session,
            actor="system:worker:draft_qa",
            action="draft.qa",
            entity_type="message_draft",
            entity_id=draft.id,
            correlation={"outreach_id": str(outreach.id)},
            detail={"qa_status": check.status, "origin": draft.origin},
        )


async def handle_followup(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    send_provider: EmailProvider,
) -> None:
    try:
        await send_orchestrator.execute_followup_send(
            session,
            outreach_id=uuid.UUID(job.payload["outreach_id"]),
            provider=send_provider,
            fernet=get_fernet(env=settings.env),
            clock=SystemClock(),
            recipient_allowlist=(
                frozenset(settings.staging_allowlist) if settings.env == "staging" else None
            ),  # D23: staging follow-ups respect the allowlist too
        )
    except (send_orchestrator.GateError, send_orchestrator.UnknownOutcomeError) as exc:
        raise PermanentJobError(str(exc)) from exc
    # RateLimitExceeded propagates: the runner requeues per Retry-After / next window.


def build_send_handler(settings: Settings, provider: EmailProvider | None = None) -> Handler:
    async def _handler(session: AsyncSession, job: Job) -> None:
        await handle_send(session, job, settings=settings, provider=provider)

    return _handler


def build_handler(
    queue: str,
    settings: Settings,
    *,
    send_provider: EmailProvider,
    inbound_provider: InboundProvider,
) -> Handler:
    async def _send(session: AsyncSession, job: Job) -> None:
        await handle_send(session, job, settings=settings, provider=send_provider)

    async def _inbound(session: AsyncSession, job: Job) -> None:
        await handle_inbound(session, job, settings=settings, provider=inbound_provider)

    async def _reconcile(session: AsyncSession, job: Job) -> None:
        await handle_reconcile(session, job, provider=inbound_provider)

    async def _scheduler(session: AsyncSession, job: Job) -> None:
        await handle_scheduler(session, job, settings=settings, send_provider=send_provider)

    async def _followup(session: AsyncSession, job: Job) -> None:
        await handle_followup(session, job, settings=settings, send_provider=send_provider)

    async def _draft_qa(session: AsyncSession, job: Job) -> None:
        await handle_draft_qa(session, job, settings=settings)

    handlers: dict[str, Handler] = {
        "send": _send,
        "inbound": _inbound,
        "reconcile": _reconcile,
        "scheduler": _scheduler,
        "followup": _followup,
        "draft_qa": _draft_qa,
    }
    if queue not in handlers:
        raise ValueError(f"unknown queue: {queue}")
    return handlers[queue]

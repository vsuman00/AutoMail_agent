"""Queue handlers. Each is idempotent (ADR-006) and classifies its own errors."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import TYPE_CHECKING, cast

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.crypto import decrypt_str, get_fernet, get_pepper
from app.db.models import Job, ProviderConnection
from app.domain.error_codes import SEND_DISABLED
from app.providers.base import EmailProvider, InboundProvider
from app.providers.fake import FakeProvider
from app.services import (
    campaign_preparation_service,
    followup_service,
    inbound_service,
    reconcile_service,
    send_orchestrator,
)
from app.workers.runner import PermanentJobError

if TYPE_CHECKING:
    from app.sync.base import SheetsAdapter

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


def _clock(session: AsyncSession) -> Clock:
    """Use the runner's clock, with a system-clock fallback for direct calls."""
    return cast(Clock, session.info.get("clock") or SystemClock())


async def handle_send(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    provider: EmailProvider | None = None,
) -> None:
    if not settings.sending_enabled:
        raise PermanentJobError(SEND_DISABLED)
    outreach_id = uuid.UUID(job.payload["outreach_id"])
    provider = provider or FakeProvider()
    fernet = get_fernet(env=settings.env)
    allowlist = frozenset(settings.staging_allowlist) if settings.env == "staging" else None
    lease_check = getattr(session.info.get("lease_guard"), "assert_held", None)
    try:
        await send_orchestrator.execute_send(
            session,
            outreach_id=outreach_id,
            provider=provider,
            fernet=fernet,
            clock=_clock(session),
            recipient_allowlist=allowlist,
            enforce_connected_sender=settings.provider_kind == "gmail",
            lease_check=lease_check,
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
        clock=_clock(session),
    )


async def handle_reconcile(
    session: AsyncSession,
    job: Job,
    *,
    provider: InboundProvider,
) -> None:
    outcome = await reconcile_service.reconcile_once(
        session, provider=provider, job=job, clock=_clock(session)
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
    clock = _clock(session)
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

    # One sheet_sync job per tracked document each beat (ARCH §18 queue row).
    # The per-hour idempotency key means duplicate ticks can't double-enqueue.
    from app.db.models import SpreadsheetDocument

    documents = (await session.execute(select(SpreadsheetDocument.id))).scalars().all()
    for document_id in documents:
        await session.execute(
            pg_insert(Job)
            .values(
                queue="sheet_sync",
                payload={"document_id": str(document_id)},
                idempotency_key=f"job:sheet_sync:{document_id}:{next_hour.isoformat()}",
                correlation_id=document_id,
                run_at=now,
                visible_at=now,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )

    # Daily retention pass (DECISIONS O3/O4). Keyed by date so the hourly beat
    # enqueues it once per day, whenever the laptop happens to be awake.
    await session.execute(
        pg_insert(Job)
        .values(
            queue="retention",
            payload={"day": now.date().isoformat()},
            idempotency_key=f"job:retention:{now.date().isoformat()}",
            run_at=now,
            visible_at=now,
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


async def handle_campaign_prepare(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
) -> None:
    """Prepare one selected outreach and advance its durable operation."""
    await campaign_preparation_service.prepare_one(
        session,
        job=job,
        settings=settings,
        clock=_clock(session),
    )


async def handle_retention(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
) -> None:
    """Data-retention pass (DECISIONS O3/O4). Purges/redacts expired contact PII and
    raw inbound payloads; suppression hashes always survive (ADR-005). Idempotent —
    redaction markers make a repeat run a no-op."""
    from app.services import retention_service

    report = await retention_service.run_retention(
        session,
        clock=_clock(session),
        contact_days=settings.retention_contact_days,
        inbound_days=settings.retention_inbound_days,
    )
    job.payload = {**job.payload, "retention_report": report.as_dict()}


async def handle_sheet_sync(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    sheets_adapter: "SheetsAdapter | None" = None,
) -> None:
    """Spreadsheet sync beat (ARCH §18; Gate 5). One pass = import (sheet → DB,
    honoring the direction matrix and sheet DNC) then export (platform state →
    platform-owned columns). A sheet outage requeues via backoff — platform state
    is never lost; conflicts quarantine, never overwrite (D16/D17)."""
    from app.db.models import SpreadsheetDocument
    from app.sync import engine
    from app.sync.adapter_factory import build_sheets_adapter
    from app.sync.base import SheetUnavailableError

    document = await session.get(SpreadsheetDocument, uuid.UUID(job.payload["document_id"]))
    if document is None:
        return  # document deleted — nothing to sync
    adapter = sheets_adapter or build_sheets_adapter(settings)
    clock = _clock(session)
    fernet = get_fernet(env=settings.env)
    pepper = get_pepper(env=settings.env)
    document.sync_state = "syncing"
    await session.flush()
    try:
        await engine.sync_document(
            session,
            adapter=adapter,
            document=document,
            user_id=document.user_id,
            clock=clock,
            fernet=fernet,
            pepper=pepper,
        )
        counts = await engine.export_document(
            session,
            adapter=adapter,
            document=document,
            fernet=fernet,
            clock=clock,
        )
    except SheetUnavailableError as exc:
        document.sync_state = "pending"  # SYNC_PENDING — platform state safe (Gate 5)
        await session.flush()
        raise RuntimeError("sheet_unavailable") from exc
    job.payload = {**job.payload, "sync_counts": counts}  # observability: last pass


async def handle_followup(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    send_provider: EmailProvider,
) -> None:
    if not settings.sending_enabled:
        raise PermanentJobError(SEND_DISABLED)
    lease_check = getattr(session.info.get("lease_guard"), "assert_held", None)
    try:
        await send_orchestrator.execute_followup_send(
            session,
            outreach_id=uuid.UUID(job.payload["outreach_id"]),
            provider=send_provider,
            fernet=get_fernet(env=settings.env),
            clock=_clock(session),
            recipient_allowlist=(
                frozenset(settings.staging_allowlist) if settings.env == "staging" else None
            ),  # D23: staging follow-ups respect the allowlist too
            enforce_connected_sender=settings.provider_kind == "gmail",
            lease_check=lease_check,
        )
    except send_orchestrator.FollowupApprovalRequired:
        # Draft creation is a successful queue operation. The reviewer will
        # enqueue the approval-bound send job after deciding.
        return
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
    sheets_adapter: "SheetsAdapter | None" = None,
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

    async def _campaign_prepare(session: AsyncSession, job: Job) -> None:
        await handle_campaign_prepare(session, job, settings=settings)

    async def _sheet_sync(session: AsyncSession, job: Job) -> None:
        await handle_sheet_sync(session, job, settings=settings, sheets_adapter=sheets_adapter)

    async def _retention(session: AsyncSession, job: Job) -> None:
        await handle_retention(session, job, settings=settings)

    handlers: dict[str, Handler] = {
        "send": _send,
        "inbound": _inbound,
        "reconcile": _reconcile,
        "scheduler": _scheduler,
        "followup": _followup,
        "draft_qa": _draft_qa,
        "campaign_prepare": _campaign_prepare,
        "sheet_sync": _sheet_sync,
        "retention": _retention,
    }
    if queue not in handlers:
        raise ValueError(f"unknown queue: {queue}")
    return handlers[queue]

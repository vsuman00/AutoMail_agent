"""ADR-007 / Gate-2: timeout → UNKNOWN → reconcile job enqueued → resolves
exactly once; not-found after retries → PROVIDER_REJECTED (never blind retry)."""

import pytest
from sqlalchemy import select

from app.db.models import DeliveryEvent, Job, MessageDraft, SendAttempt
from app.domain.states import FollowupState
from app.providers.fake import FakeProvider
from app.services import approval_service, followup_service, reconcile_service, send_orchestrator
from app.services.send_orchestrator import UnknownOutcomeError
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration, pytest.mark.failure]


class ExplodingProvider:
    name = "exploding"

    async def submit(self, message, *, idempotency_key):
        raise RuntimeError("socket dropped after provider handoff")


async def _timeout_ctx(db, base, fernet, pepper, clock):
    """Send against a provider that times out."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider(script={"acme.com": "timeout"})
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    return ctx, provider


async def test_timeout_enqueues_reconcile_and_unknown(db, base, fernet, pepper, clock) -> None:
    ctx, _ = await _timeout_ctx(db, base, fernet, pepper, clock)
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_OUTCOME_UNKNOWN"
    job = await db.scalar(select(Job).where(Job.queue == "reconcile", Job.status == "queued"))
    assert job is not None
    assert job.payload["outreach_id"] == str(ctx.outreach.id)
    attempt = await db.scalar(select(SendAttempt).where(SendAttempt.outreach_id == ctx.outreach.id))
    assert attempt.result == "timeout_unknown"


async def test_provider_exception_becomes_one_reconciliation_job(
    db, base, fernet, pepper, clock
) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    with pytest.raises(UnknownOutcomeError, match="provider_outcome_unknown"):
        await send_orchestrator.execute_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=ExplodingProvider(),
            fernet=fernet,
            clock=clock,
        )

    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_OUTCOME_UNKNOWN"
    attempt = await db.scalar(select(SendAttempt).where(SendAttempt.outreach_id == ctx.outreach.id))
    assert attempt is not None and attempt.result == "timeout_unknown"
    jobs = (
        await db.scalars(
            select(Job).where(
                Job.queue == "reconcile",
                Job.payload["outreach_id"].astext == str(ctx.outreach.id),
            )
        )
    ).all()
    assert len(jobs) == 1


async def test_followup_provider_exception_also_reconciles(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    accepted_provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=accepted_provider, fernet=fernet, clock=clock
    )
    ctx.campaign.followup_template_version_id = base.tv.id
    schedule = await followup_service.schedule_followup(
        db,
        outreach=ctx.outreach,
        campaign=ctx.campaign,
        contact=ctx.contact,
        clock=clock,
    )
    assert schedule is not None
    schedule.state = FollowupState.DUE
    await db.commit()

    with pytest.raises(send_orchestrator.FollowupApprovalRequired):
        await send_orchestrator.execute_followup_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=accepted_provider,
            fernet=fernet,
            clock=clock,
        )
    draft = await db.scalar(
        select(MessageDraft).where(
            MessageDraft.outreach_id == ctx.outreach.id, MessageDraft.stage == "followup_1"
        )
    )
    assert draft is not None
    await approval_service.decide(
        db,
        draft=draft,
        outreach=ctx.outreach,
        decision="approved",
        decided_by="user:owner",
        clock=clock,
    )
    await db.commit()

    with pytest.raises(UnknownOutcomeError, match="provider_outcome_unknown"):
        await send_orchestrator.execute_followup_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=ExplodingProvider(),
            fernet=fernet,
            clock=clock,
        )

    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_OUTCOME_UNKNOWN"
    attempt = await db.scalar(
        select(SendAttempt).where(
            SendAttempt.outreach_id == ctx.outreach.id, SendAttempt.stage == "followup_1"
        )
    )
    assert attempt is not None and attempt.result == "timeout_unknown"


async def test_reconcile_finds_sent_and_resolves_accepted(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _timeout_ctx(db, base, fernet, pepper, clock)
    job = await db.scalar(select(Job).where(Job.queue == "reconcile"))
    job.attempts = 1
    # provider actually accepted before the timeout — it has the message
    provider.sent_registry[ctx.outreach.rfc_message_id] = "fake-99"
    outcome = await reconcile_service.reconcile_once(db, provider=provider, job=job, clock=clock)
    await db.commit()
    assert outcome == "accepted"
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_ACCEPTED"
    assert ctx.outreach.provider_message_id == "fake-99"
    events = await db.scalar(
        select(DeliveryEvent).where(
            DeliveryEvent.outreach_id == ctx.outreach.id, DeliveryEvent.kind == "accepted"
        )
    )
    assert events is not None


async def test_reconcile_not_found_after_max_attempts_marks_rejected(
    db, base, fernet, pepper, clock
) -> None:
    ctx, provider = await _timeout_ctx(db, base, fernet, pepper, clock)
    job = await db.scalar(select(Job).where(Job.queue == "reconcile"))
    job.attempts = job.max_attempts  # final try — provider confirms nothing
    outcome = await reconcile_service.reconcile_once(db, provider=provider, job=job, clock=clock)
    await db.commit()
    assert outcome == "not_found_rejected"
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_REJECTED"  # safe terminal — no ghost sends


async def test_reconcile_before_max_retries(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _timeout_ctx(db, base, fernet, pepper, clock)
    job = await db.scalar(select(Job).where(Job.queue == "reconcile"))
    job.attempts = 1
    outcome = await reconcile_service.reconcile_once(db, provider=provider, job=job, clock=clock)
    assert outcome == "not_found_retry"
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_OUTCOME_UNKNOWN"  # still pinned

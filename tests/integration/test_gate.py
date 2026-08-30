"""Gate-1 negative proofs (ADR-004/013/014): each test corrupts exactly one
precondition and asserts the send gate refuses — with zero provider calls."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core.config import Settings
from app.core.crypto import encrypt_str
from app.db.models import Approval, Job, Outreach, ProviderConnection, SuppressionEntry
from app.domain import safety
from app.providers.fake import FakeProvider
from app.services import send_orchestrator
from app.services.send_orchestrator import GateError, RateLimitExceeded, UnknownOutcomeError
from app.workers.handlers import handle_followup, handle_send
from app.workers.runner import PermanentJobError
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration, pytest.mark.failure]


async def _send(db, ctx, fernet, clock, provider):
    return await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )


async def test_disabled_sending_stops_worker_before_provider(
    db, base, fernet, pepper, clock
) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    job = Job(
        queue="send",
        payload={"outreach_id": str(ctx.outreach.id)},
        idempotency_key="send-disabled-gate",
    )
    db.add(job)
    await db.flush()
    provider = FakeProvider()

    with pytest.raises(PermanentJobError, match=r"send\.disabled"):
        await handle_send(
            db,
            job,
            settings=Settings(env="dev", llm_mode="off", sending_enabled=False),
            provider=provider,
        )

    assert provider.calls == []


async def test_disabled_followup_stops_before_provider(db) -> None:
    job = Job(queue="followup", payload={}, idempotency_key="followup-disabled-gate")
    provider = FakeProvider()

    with pytest.raises(PermanentJobError, match=r"send\.disabled"):
        await handle_followup(
            db,
            job,
            settings=Settings(env="dev", llm_mode="off", sending_enabled=False),
            send_provider=provider,
        )

    assert provider.calls == []


async def test_blocks_unapproved_draft(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await db.execute(
        update(Approval).where(Approval.draft_id == ctx.draft.id).values(decision="rejected")
    )
    await db.execute(
        update(Outreach).where(Outreach.id == ctx.outreach.id).values(state="READY_FOR_REVIEW")
    )
    await db.commit()
    # move it back to SCHEDULED without a valid approval (simulates inconsistency)
    await db.execute(
        update(Outreach).where(Outreach.id == ctx.outreach.id).values(state="SCHEDULED")
    )
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(GateError, match="no_approved_draft"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_blocks_tampered_draft(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    # post-approval edit: body changed → content hash must not match (ADR-004)
    ctx.draft.body_enc = encrypt_str(fernet, "tampered body with fake claims")
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(GateError, match="content_hash_mismatch"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_blocks_expired_approval(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    clock.advance(timedelta(days=15))  # approval TTL is 14 days
    provider = FakeProvider()
    with pytest.raises(GateError, match="approval_expired"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_blocks_global_halt(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await safety.set_halt(
        db, scope="global", scope_id=None, reason="operator halt", set_by="user:owner"
    )
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(GateError, match="safety_halt:global"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_blocks_suppressed_contact(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    db.add(
        SuppressionEntry(
            email_hash=ctx.contact.normalized_email_hash,
            scope="email",
            reason="unsubscribe",
            source="operator_ui",
            created_by="user:owner",
        )
    )
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(GateError, match="suppressed"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_blocks_when_campaign_not_running(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.state = "PAUSED"
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(GateError, match="campaign_not_running"):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []


async def test_unknown_outcome_never_resubmits(db, base, fernet, pepper, clock) -> None:
    """ADR-007: crash-after-gate simulation — attempt exists, result unknown."""
    from app.db.models import SendAttempt

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.outreach.state = "SENDING"
    db.add(
        SendAttempt(
            outreach_id=ctx.outreach.id,
            stage="initial",
            idempotency_key=f"initial:{ctx.outreach.id}",
            gate_snapshot={},
            result=None,  # crashed before the provider response was recorded
        )
    )
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(UnknownOutcomeError):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []  # no blind retry
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_OUTCOME_UNKNOWN"


async def test_rate_limit_blocks_and_requeues(db, base, fernet, pepper, clock) -> None:
    from app.db.models import RateLimitBucket

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    day = clock.now().date().isoformat()
    db.add(RateLimitBucket(key=f"identity:{base.identity.id}:day:{day}", tokens=0, capacity=5))
    await db.commit()
    provider = FakeProvider()
    with pytest.raises(RateLimitExceeded):
        await _send(db, ctx, fernet, clock, provider)
    assert provider.calls == []
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "SCHEDULED"  # untouched — safe to retry later


async def test_duplicate_execution_single_provider_call(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    first = await _send(db, ctx, fernet, clock, provider)
    assert first.result == "accepted"
    second = await _send(db, ctx, fernet, clock, provider)  # replay
    assert second.id == first.id
    assert len(provider.calls) == 1


async def test_broken_reference_chain(db, base, fernet, pepper, clock) -> None:
    provider = FakeProvider()
    with pytest.raises(GateError, match="outreach_missing"):
        await send_orchestrator.execute_send(
            db, outreach_id=uuid.uuid4(), provider=provider, fernet=fernet, clock=clock
        )
    assert provider.calls == []


async def test_staging_allowlist_blocks_non_allowlisted(db, base, fernet, pepper, clock) -> None:
    """D23: in staging the gate hard-blocks recipients outside the allowlist."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    with pytest.raises(GateError, match="staging_allowlist"):
        await send_orchestrator.execute_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=provider,
            fernet=fernet,
            clock=clock,
            recipient_allowlist=frozenset({"someone-else@gmail.com"}),
        )
    assert provider.calls == []
    # allowlisted recipient passes the check
    attempt = await send_orchestrator.execute_send(
        db,
        outreach_id=ctx.outreach.id,
        provider=provider,
        fernet=fernet,
        clock=clock,
        recipient_allowlist=frozenset({"recruiter@acme.com"}),
    )
    assert attempt.result == "accepted"


async def test_gmail_sender_must_match_connected_account(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    db.add(
        ProviderConnection(
            user_id=base.user.id,
            provider="gmail",
            scopes=[],
            refresh_token_ref="gmail-refresh-token",
            account_email="different@gmail.com",
            status="valid",
        )
    )
    await db.commit()
    provider = FakeProvider()

    with pytest.raises(GateError, match="sender_not_connected_gmail_account"):
        await send_orchestrator.execute_send(
            db,
            outreach_id=ctx.outreach.id,
            provider=provider,
            fernet=fernet,
            clock=clock,
            enforce_connected_sender=True,
        )
    assert provider.calls == []

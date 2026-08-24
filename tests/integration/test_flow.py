"""Gate-1 happy path: import → eligibility → approve → draft → approve → enqueue
→ worker send (fake provider) → full audit chain. Plus import hygiene proofs."""

import pytest
from sqlalchemy import func, select

from app.db.models import AuditEvent, Contact, DeliveryEvent, Job, Outreach, SendAttempt
from app.providers.fake import FakeProvider
from app.services import campaign_service
from app.workers.handlers import build_send_handler
from app.workers.runner import run_once
from tests.integration.conftest import requires_db
from tests.integration.helpers import import_csv

pytestmark = [requires_db, pytest.mark.integration]

MESSY_CSV = """email,name,company,title,region
recruiter@acme.com,Jane Doe,Acme Corp,Talent Partner,US
recruiter@acme.com,Jane Duplicate,Acme Corp,Talent Partner,US
,No Email,Acme Corp,,
not-an-email,Bad Syntax,Acme Corp,,
throwaway@mailinator.com,Disposable Dora,Nowhere,,
"""


async def test_import_quarantine_and_dedup(db, base, fernet, pepper, clock) -> None:
    summary = await import_csv(db, base, fernet, pepper, clock, MESSY_CSV)
    await db.commit()
    assert summary.total == 5
    assert summary.imported == 2  # recruiter@acme.com + throwaway@mailinator.com
    assert summary.duplicates == 1  # in-file duplicate of recruiter@acme.com
    assert len(summary.quarantined) == 2  # empty email + bad syntax
    reasons = {q["error"] for q in summary.quarantined}
    assert reasons == {"empty_email", "normalize:must contain exactly one @"}

    # disposable domains import fine (they are blocked at eligibility, not import)
    dora = await db.scalar(select(Contact).where(Contact.display_name == "Disposable Dora"))
    assert dora.validation["disposable"] is True

    # re-importing the same file => everything valid is now an existing duplicate
    again = await import_csv(db, base, fernet, pepper, clock, MESSY_CSV)
    assert again.duplicates == 3
    assert again.imported == 0


async def test_full_campaign_flow_sends_exactly_once(
    db, db_factory, base, fernet, pepper, clock, settings
) -> None:
    from tests.integration.helpers import advance_to_sendable

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    handler = build_send_handler(
        settings.model_copy(update={"sending_enabled": True}), provider=provider
    )

    worked_first = await run_once(db_factory, "send", worker_id="w1", clock=clock, handler=handler)
    worked_second = await run_once(db_factory, "send", worker_id="w1", clock=clock, handler=handler)

    assert worked_first is True
    assert worked_second is False  # queue drained; nothing to redo

    assert len(provider.calls) == 1  # Gate-1 criterion 1: no duplicate sends
    sent = provider.calls[0]
    assert sent.to == "recruiter@acme.com"
    assert "Jane" in sent.body
    assert sent.list_unsubscribe_mailto == "owner@x.com"

    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_ACCEPTED"

    attempt = await db.scalar(select(SendAttempt).where(SendAttempt.outreach_id == ctx.outreach.id))
    assert attempt.result == "accepted"
    assert len(attempt.gate_snapshot["checks"]) == 8

    events = await db.scalar(
        select(func.count())
        .select_from(DeliveryEvent)
        .where(DeliveryEvent.outreach_id == ctx.outreach.id, DeliveryEvent.kind == "accepted")
    )
    assert events == 1

    # Gate-1 criterion 8: complete audit trail for this outreach
    all_events = (await db.execute(select(AuditEvent))).scalars().all()
    chain = [
        e
        for e in all_events
        if str(ctx.outreach.id) in str(e.correlation) or e.entity_id == ctx.outreach.id
    ]
    actions = {e.action for e in chain}
    assert {"draft.generated", "draft.approved", "send.accepted"} <= actions


async def test_enqueue_is_idempotent(db, base, fernet, pepper, clock) -> None:
    from tests.integration.helpers import advance_to_sendable

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    again = await campaign_service.enqueue_approved(
        db, campaign=ctx.campaign, batch=ctx.batch, actor="user:owner", clock=clock
    )
    await db.commit()
    assert again == 0  # second enqueue adds no jobs (outreach already SCHEDULED)
    jobs = await db.scalar(select(func.count()).select_from(Job).where(Job.queue == "send"))
    assert jobs == 1


async def test_outreach_states_progress(db, base, fernet, pepper, clock) -> None:
    from tests.integration.helpers import advance_to_sendable

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    assert ctx.outreach.state == "SCHEDULED"
    states = (await db.execute(select(Outreach.state))).scalars().all()
    assert states == ["SCHEDULED"]

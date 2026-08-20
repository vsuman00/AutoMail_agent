"""Phase 6 retention proofs (DECISIONS O3/O4; ARCH §22).

O3 — contacts: never-campaigned rows are purged, campaigned rows are tombstoned in
place (audit chain intact), engaged rows are untouched, and the suppression hash
always survives.
O4 — raw inbound payloads and import rows are redacted after the window while the
classification we acted on stays.
Both passes are idempotent and driven by DB-backed policy, not constants.
"""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.crypto import decrypt_str, email_hash, encrypt_str
from app.db.models import (
    AuditEvent,
    CampaignContact,
    Contact,
    ContactAttribute,
    ImportBatch,
    ImportRow,
    InboundMessage,
    InboxEvent,
    Job,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SuppressionEntry,
)
from app.domain.states import OutreachState
from app.providers.fake import FakeProvider
from app.services import retention_service, send_orchestrator
from app.workers.handlers import build_handler, handle_scheduler
from app.workers.runner import run_once
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]

CONTACT_DAYS = 365
INBOUND_DAYS = 90


async def _contact(
    db, base, fernet, pepper, clock, *, email: str, age_days: int, name: str = "Old Contact"
) -> Contact:
    contact = Contact(
        user_id=base.user.id,
        normalized_email_hash=email_hash(pepper, email),
        email_enc=encrypt_str(fernet, email),
        display_name=name,
        job_title="Recruiter",
        source_type="csv",
        source_reference="old.csv#row2",
        source_collected_at=clock.now() - timedelta(days=age_days),
        region="US",
        validation={"syntax_ok": True},
        status="imported",
    )
    db.add(contact)
    await db.flush()
    db.add(
        ContactAttribute(
            contact_id=contact.id,
            key="notes",
            value_enc=encrypt_str(fernet, "met at a conference"),
            original_header="notes",
        )
    )
    await db.flush()
    return contact


async def test_never_campaigned_stale_contact_is_purged(db, base, fernet, pepper, clock) -> None:
    contact = await _contact(
        db, base, fernet, pepper, clock, email="ancient@acme.com", age_days=400
    )
    contact_id = contact.id
    await db.commit()

    report = await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()

    assert report.contacts_purged == 1 and report.contacts_redacted == 0
    assert report.attributes_deleted == 1
    assert await db.get(Contact, contact_id) is None
    assert (
        int(
            await db.scalar(
                select(func.count())
                .select_from(ContactAttribute)
                .where(ContactAttribute.contact_id == contact_id)
            )
            or 0
        )
        == 0
    )
    event = await db.scalar(select(AuditEvent).where(AuditEvent.action == "retention.contacts"))
    assert event is not None and event.detail["purged"] == 1


async def test_fresh_contact_is_left_alone(db, base, fernet, pepper, clock) -> None:
    fresh = await _contact(db, base, fernet, pepper, clock, email="recent@acme.com", age_days=10)
    await db.commit()

    report = await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()
    assert report.contacts_purged == 0 and report.contacts_redacted == 0
    await db.refresh(fresh)
    assert decrypt_str(fernet, fresh.email_enc) == "recent@acme.com"
    assert fresh.redacted_at is None


async def test_campaigned_contact_is_tombstoned_not_deleted(
    db, base, fernet, pepper, clock
) -> None:
    """A contact with history keeps its row (audit chain + dedup hash) but loses
    every piece of PII."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=FakeProvider(), fernet=fernet, clock=clock
    )
    ctx.outreach.state = OutreachState.COMPLETED_NO_REPLY  # conversation over
    ctx.contact.source_collected_at = clock.now() - timedelta(days=400)
    hashed = ctx.contact.normalized_email_hash
    contact_id = ctx.contact.id
    await db.commit()

    report = await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()

    assert report.contacts_redacted == 1 and report.contacts_purged == 0
    survivor = await db.get(Contact, contact_id)
    assert survivor is not None
    assert survivor.email_enc == "" and survivor.display_name == "[redacted]"
    assert survivor.job_title is None and survivor.region is None
    assert survivor.status == "redacted" and survivor.redacted_at is not None
    assert survivor.normalized_email_hash == hashed  # dedup + suppression anchor
    # The correlation chain survives: campaign membership and outreach are intact.
    assert await db.get(CampaignContact, ctx.outreach.campaign_contact_id) is not None
    assert await db.get(type(ctx.outreach), ctx.outreach.id) is not None
    # Import rows for that contact lose their raw PII payload.
    rows = (
        (await db.execute(select(ImportRow).where(ImportRow.contact_id == contact_id)))
        .scalars()
        .all()
    )
    assert rows and all(row.raw == {} and row.redacted_at is not None for row in rows)


async def test_engaged_contact_is_never_touched(db, base, fernet, pepper, clock) -> None:
    """A live conversation (or open follow-up) protects the row regardless of age."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=FakeProvider(), fernet=fernet, clock=clock
    )
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.PROVIDER_ACCEPTED  # still live
    ctx.contact.source_collected_at = clock.now() - timedelta(days=900)
    await db.commit()

    report = await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()
    assert report.contacts_skipped_engaged == 1
    assert report.contacts_purged == 0 and report.contacts_redacted == 0
    await db.refresh(ctx.contact)
    assert decrypt_str(fernet, ctx.contact.email_enc) != ""
    assert ctx.contact.redacted_at is None


async def test_suppression_hash_survives_purge_and_redaction(
    db, base, fernet, pepper, clock
) -> None:
    """ARCH §22: deleting a contact never deletes the suppression hash."""
    opted_out = await _contact(
        db, base, fernet, pepper, clock, email="optout@acme.com", age_days=500
    )
    db.add(
        SuppressionEntry(
            email_hash=opted_out.normalized_email_hash,
            scope="email",
            reason="unsubscribe",
            source="reply",
            created_by="system:inbound",
        )
    )
    hashed = opted_out.normalized_email_hash
    await db.commit()

    report = await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()
    assert report.contacts_purged == 1
    assert report.suppressions_retained >= 1

    survivor = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == hashed, SuppressionEntry.active.is_(True)
        )
    )
    assert survivor is not None  # a re-import of the same address stays suppressed


async def test_purge_clears_sheet_mapping_reference(db, base, fernet, pepper, clock) -> None:
    """A purged contact must not leave a dangling sheet mapping."""
    contact = await _contact(db, base, fernet, pepper, clock, email="mapped@acme.com", age_days=400)
    connection = SpreadsheetConnection(user_id=base.user.id, provider="google_sheets")
    db.add(connection)
    await db.flush()
    document = SpreadsheetDocument(
        user_id=base.user.id,
        connection_id=connection.id,
        external_id="sheet-retention",
        sheet_tab="Sheet1",
        header_map={"email": "A"},
    )
    db.add(document)
    await db.flush()
    mapping = SpreadsheetRowMapping(
        document_id=document.id,
        external_row_id="r1",
        contact_id=contact.id,
        state="active",
    )
    db.add(mapping)
    await db.commit()

    await retention_service.purge_contacts(db, clock=clock, retention_days=CONTACT_DAYS)
    await db.commit()
    await db.refresh(mapping)
    assert mapping.contact_id is None and mapping.state == "deleted"


async def test_inbound_payloads_are_redacted_after_the_window(
    db, base, fernet, pepper, clock
) -> None:
    """O4: rationale/reply headers and dedup payloads go; the classification stays."""
    old = InboundMessage(
        provider_message_id="old-msg-1",
        thread_id="t-1",
        from_hash="a" * 64,
        classification="reply",
        classification_rationale="Jane wrote: call me at 555-0100 about the Acme role",
        in_reply_to="<outreach-1@automail.local>",
        received_at=clock.now() - timedelta(days=200),
    )
    recent = InboundMessage(
        provider_message_id="recent-msg-1",
        from_hash="b" * 64,
        classification="reply",
        classification_rationale="fresh rationale",
        received_at=clock.now() - timedelta(days=5),
    )
    db.add_all([old, recent])
    db.add(
        InboxEvent(
            provider="fake",
            external_id="evt-old",
            kind="reply",
            payload={"snippet": "call me at 555-0100"},
        )
    )
    batch = ImportBatch(user_id=base.user.id, source_type="csv", source_reference="old.csv")
    db.add(batch)
    await db.flush()
    db.add(
        ImportRow(
            batch_id=batch.id,
            row_no=2,
            raw={"email": "someone@acme.com", "name": "Someone"},
            status="imported",
        )
    )
    await db.commit()

    # Age the created_at columns (server defaults are "now").
    from sqlalchemy import text

    await db.execute(text("UPDATE inbox_event SET created_at = now() - interval '200 days'"))
    await db.execute(text("UPDATE import_row SET created_at = now() - interval '200 days'"))
    await db.commit()

    report = await retention_service.redact_inbound(db, clock=clock, retention_days=INBOUND_DAYS)
    await db.commit()

    assert report.inbound_redacted == 1
    assert report.inbox_events_redacted == 1
    assert report.import_rows_redacted == 1

    await db.refresh(old)
    assert old.classification_rationale is None and old.in_reply_to is None
    assert old.classification == "reply"  # the decision we acted on stays
    assert old.redacted_at is not None

    await db.refresh(recent)
    assert recent.classification_rationale == "fresh rationale"  # inside the window

    event = await db.scalar(select(InboxEvent).where(InboxEvent.external_id == "evt-old"))
    assert event is not None and event.payload == {}
    row = await db.scalar(select(ImportRow).where(ImportRow.batch_id == batch.id))
    assert row is not None and row.raw == {} and row.redacted_at is not None
    audit_row = await db.scalar(select(AuditEvent).where(AuditEvent.action == "retention.inbound"))
    assert audit_row is not None and audit_row.detail["inbound_redacted"] == 1


async def test_retention_pass_is_idempotent(db, base, fernet, pepper, clock) -> None:
    await _contact(db, base, fernet, pepper, clock, email="twice@acme.com", age_days=400)
    old = InboundMessage(
        provider_message_id="idem-msg",
        from_hash="c" * 64,
        classification="reply",
        classification_rationale="something",
        received_at=clock.now() - timedelta(days=200),
    )
    db.add(old)
    await db.commit()

    first = await retention_service.run_retention(
        db, clock=clock, contact_days=CONTACT_DAYS, inbound_days=INBOUND_DAYS
    )
    await db.commit()
    second = await retention_service.run_retention(
        db, clock=clock, contact_days=CONTACT_DAYS, inbound_days=INBOUND_DAYS
    )
    await db.commit()

    assert first.contacts_purged == 1 and first.inbound_redacted == 1
    assert second.contacts_purged == 0 and second.contacts_redacted == 0
    assert second.inbound_redacted == 0 and second.import_rows_redacted == 0


async def test_retention_policy_is_configurable(db, base, fernet, pepper, clock) -> None:
    """D15 spirit: windows are policy inputs, not constants — a 30-day policy
    catches a contact that a 365-day policy leaves alone."""
    await _contact(db, base, fernet, pepper, clock, email="middle@acme.com", age_days=60)
    await db.commit()

    untouched = await retention_service.purge_contacts(db, clock=clock, retention_days=365)
    await db.commit()
    assert untouched.contacts_purged == 0

    caught = await retention_service.purge_contacts(db, clock=clock, retention_days=30)
    await db.commit()
    assert caught.contacts_purged == 1


async def test_pending_report_counts_due_work(db, base, fernet, pepper, clock) -> None:
    await _contact(db, base, fernet, pepper, clock, email="due@acme.com", age_days=400)
    await db.commit()

    report = await retention_service.pending_report(
        db, clock=clock, contact_days=CONTACT_DAYS, inbound_days=INBOUND_DAYS
    )
    assert report["contacts_due"] == 1
    assert report["contacts_redacted_total"] == 0
    assert "contact_cutoff" in report and "inbound_cutoff" in report


async def test_retention_worker_and_daily_beat(
    db, db_factory, base, settings, fernet, pepper, clock
) -> None:
    """The scheduler beat enqueues one retention job per day and the worker runs it."""
    await _contact(db, base, fernet, pepper, clock, email="worker@acme.com", age_days=400)
    beat = Job(
        queue="scheduler",
        payload={"beat": True},
        idempotency_key="retention-beat",
        run_at=clock.now(),
        visible_at=clock.now(),
    )
    db.add(beat)
    await db.commit()

    await handle_scheduler(db, beat, settings=settings, send_provider=FakeProvider())
    await handle_scheduler(db, beat, settings=settings, send_provider=FakeProvider())  # idempotent
    await db.commit()
    jobs = (await db.execute(select(Job).where(Job.queue == "retention"))).scalars().all()
    assert len(jobs) == 1  # one per day, however often the hourly beat ticks
    assert jobs[0].idempotency_key.startswith("job:retention:")
    assert jobs[0].payload["day"] == jobs[0].idempotency_key.rsplit(":", 1)[-1]

    # Make the enqueued job claimable under the frozen clock, then run the worker.
    jobs[0].run_at = clock.now()
    jobs[0].visible_at = clock.now()
    await db.commit()

    handler = build_handler(
        "retention",
        settings,
        send_provider=FakeProvider(),
        inbound_provider=FakeProvider(),
    )
    assert await run_once(db_factory, "retention", worker_id="w1", clock=clock, handler=handler)

    job = await db.scalar(select(Job).where(Job.queue == "retention"))
    assert job is not None
    await db.refresh(job)
    assert job.status == "done"
    assert job.payload["retention_report"]["contacts_purged"] == 1
    assert await db.scalar(select(Contact).where(Contact.display_name == "Old Contact")) is None

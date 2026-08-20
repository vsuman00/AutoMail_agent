"""Phase 5 (Gate 5) proofs — ARCH §18, D16/D17:

1. a sheet outage mid-campaign loses nothing (writes stay pending, platform
   state intact, flushed when the sheet comes back);
2. conflicts quarantine and are resolved by a human (never silent overwrite);
3. a sheet Do-Not-Contact flag suppresses BEFORE any future send (blocks a
   scheduled follow-up).
"""

from datetime import timedelta

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.crypto import decrypt_str
from app.db.models import (
    Contact,
    FollowupSchedule,
    Job,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SuppressionEntry,
    SyncAttempt,
    SyncConflict,
)
from app.domain.states import FollowupState, OutreachState
from app.providers.fake import FakeProvider
from app.services import send_orchestrator
from app.services.send_orchestrator import GateError
from app.sync import engine
from app.sync.fake_sheets import FakeSheets
from app.workers.handlers import build_handler, handle_scheduler
from app.workers.runner import run_once
from tests.integration.conftest import FakeMx, requires_db
from tests.integration.helpers import advance_to_sendable, import_csv

pytestmark = [requires_db, pytest.mark.integration]

HEADER_MAP = {"email": "A", "name": "B", "do_not_contact": "G", "send_status": "D"}


async def _setup(db, base, fake: FakeSheets, *, row_id: str = "row-1", cells: dict[str, str]):
    """One tracked sheet with one pre-seeded row (revision 0)."""
    connection = SpreadsheetConnection(user_id=base.user.id, provider="google_sheets")
    db.add(connection)
    await db.flush()
    document = SpreadsheetDocument(
        user_id=base.user.id,
        connection_id=connection.id,
        external_id="sheet-1",
        title="Recruiters",
        sheet_tab="Sheet1",
        header_map=dict(HEADER_MAP),
    )
    db.add(document)
    await db.flush()
    fake.upsert_row(document.external_id, "Sheet1", row_id, cells, revision=0)
    await db.commit()
    return document


async def _bind(
    db, document, *, row_id: str, contact: Contact, outreach=None, version: int = 0
) -> SpreadsheetRowMapping:
    mapping = SpreadsheetRowMapping(
        document_id=document.id,
        external_row_id=row_id,
        contact_id=contact.id,
        outreach_id=outreach.id if outreach else None,
        platform_version=version,
        state="active",
    )
    db.add(mapping)
    await db.commit()
    return mapping


async def _sync_pass(db, base, fernet, pepper, clock, fake: FakeSheets):
    """One import pass straight through the engine (mirrors the worker)."""
    document = await db.scalar(select(SpreadsheetDocument).limit(1))
    outcome = await engine.sync_document(
        db,
        adapter=fake,
        document=document,
        user_id=base.user.id,
        clock=clock,
        fernet=fernet,
        pepper=pepper,
        mx=FakeMx(),
    )
    return document, outcome


@pytest.fixture
def settings_env(settings):
    return settings  # conftest Settings(env="dev", llm_mode="off")


async def test_sheet_outage_mid_campaign_loses_nothing(
    db, db_factory, base, settings, fernet, pepper, clock
) -> None:
    """Gate 5 (part 1): outage during sync → job requeues, document stays
    SYNC_PENDING, platform state never lost; when the sheet comes back the beat
    completes and the platform-owned columns flush (nothing lost)."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    mapping = await _bind(db, document, row_id="row-1", contact=ctx.contact, outreach=ctx.outreach)

    db.add(
        Job(
            queue="sheet_sync",
            payload={"document_id": str(document.id)},
            idempotency_key="outage-1",
            run_at=clock.now(),
            visible_at=clock.now(),
        )
    )
    await db.commit()
    fake.outage = True

    handler = build_handler(
        "sheet_sync",
        settings,
        send_provider=FakeProvider(),
        inbound_provider=FakeProvider(),
        sheets_adapter=fake,
    )
    did = await run_once(db_factory, "sheet_sync", worker_id="w1", clock=clock, handler=handler)
    assert did
    job = await db.scalar(select(Job).where(Job.queue == "sheet_sync"))
    assert job is not None and job.status == "queued" and job.attempts == 1  # backoff requeue
    await db.refresh(document)
    assert document.sync_state == "pending"  # SYNC_PENDING
    assert ctx.outreach.state == OutreachState.SCHEDULED  # platform state intact
    assert ctx.contact.status == "imported"

    # Sheet recovers → the requeued job finishes the pass; the pending write flushes.
    clock.advance(timedelta(minutes=10))
    fake.outage = False
    did = await run_once(db_factory, "sheet_sync", worker_id="w1", clock=clock, handler=handler)
    assert did
    job = await db.scalar(select(Job).where(Job.queue == "sheet_sync"))
    assert job is not None
    await db.refresh(job)
    assert job.status == "done", job.last_error_code
    await db.refresh(document)
    assert document.sync_state == "idle"
    sheet_row = fake.sheets["sheet-1"]["Sheet1"]["row-1"]
    assert sheet_row["send_status"] == "SCHEDULED"
    assert sheet_row["platform_contact_id"] == str(ctx.contact.id)
    attempt = await db.scalar(select(SyncAttempt).where(SyncAttempt.row_mapping_id == mapping.id))
    assert attempt is not None and attempt.result == "written"


async def test_sheet_dnc_blocks_scheduled_followup(db, base, fernet, pepper, clock) -> None:
    """Gate 5 (part 3): a Do-Not-Contact flag in the sheet becomes suppression
    before any future send — the outreach flips to DO_NOT_CONTACT, due follow-ups
    cancel, and the follow-up gate refuses to call the provider."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.max_followups = 1
    ctx.campaign.followup_template_version_id = base.tv.id
    await db.commit()

    provider = FakeProvider()
    attempt = await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted"
    schedule = await db.scalar(
        select(FollowupSchedule).where(FollowupSchedule.outreach_id == ctx.outreach.id)
    )
    assert schedule is not None
    schedule.state = FollowupState.DUE
    schedule.due_at = clock.now()
    await db.commit()

    fake = FakeSheets()
    document = await _setup(
        db,
        base,
        fake,
        cells={"email": "recruiter@acme.com", "name": "Jane Doe", "do_not_contact": "YES"},
    )
    await _bind(db, document, row_id="row-1", contact=ctx.contact, outreach=ctx.outreach)
    _, outcome = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome.dnc_applied == 1

    suppressed = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == ctx.contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    assert suppressed is not None and suppressed.source == "sheet_dnc"
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.DO_NOT_CONTACT
    await db.refresh(schedule)
    assert schedule.state == FollowupState.CANCELLED_UNSUBSCRIBE
    assert await engine.sheet_dnc_blocks_sends(db, ctx.contact.normalized_email_hash)

    # The scheduled follow-up must die without a provider call (Gate 5 wording:
    # the flag blocks a scheduled follow-up).
    with pytest.raises(GateError):
        await send_orchestrator.execute_followup_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    assert len(provider.calls) == 1  # only the initial send ever reached the provider


async def test_email_edit_quarantines_then_sheet_wins(db, base, fernet, pepper, clock) -> None:
    """Email edits in the sheet enter re-validation — never silent overwrite; a
    human `sheet_wins` resolution adopts the new address after re-validation."""
    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    mapping = await _bind(db, document, row_id="row-1", contact=contact)

    fake.upsert_row(
        "sheet-1", "Sheet1", "row-1", {"email": "jane.new@acme.com", "name": "Jane Doe"}
    )
    _, outcome = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome.email_revalidate == 1

    # Platform email untouched; the mapping is quarantined, divergence recorded.
    await db.refresh(contact)
    assert decrypt_str(fernet, contact.email_enc) == "recruiter@acme.com"
    await db.refresh(mapping)
    assert mapping.state == "pending_revalidation"
    conflict = await db.scalar(select(SyncConflict).where(SyncConflict.field == "email"))
    assert conflict is not None and conflict.sheet_value == "jane.new@acme.com"

    # Repeated sync passes must not duplicate the quarantine row.
    await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    conflicts = (
        (await db.execute(select(SyncConflict).where(SyncConflict.field == "email")))
        .scalars()
        .all()
    )
    assert len(conflicts) == 1

    # Human resolves: adopt the re-validated sheet address.
    await engine.resolve_conflict(
        db,
        conflict=conflict,
        resolution="sheet_wins",
        resolved_by="user:owner",
        clock=clock,
        fernet=fernet,
        pepper=pepper,
    )
    await db.commit()
    await db.refresh(contact)
    assert decrypt_str(fernet, contact.email_enc) == "jane.new@acme.com"
    await db.refresh(mapping)
    assert mapping.state == "active"


async def test_platform_owned_edit_never_applied(db, base, fernet, pepper, clock) -> None:
    """A forged platform-owned value in the sheet is ignored, flagged once, and
    the authoritative platform state is re-exported instead."""
    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    await _bind(db, document, row_id="row-1", contact=contact)
    fake.upsert_row(
        "sheet-1",
        "Sheet1",
        "row-1",
        {"email": "recruiter@acme.com", "name": "Jane Doe", "send_status": "FORGED_SENT"},
    )
    _, outcome = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome.ignored == 1
    forged = await db.scalar(select(SyncConflict).where(SyncConflict.field == "send_status"))
    assert forged is not None and forged.sheet_value == "FORGED_SENT"
    await db.refresh(contact)
    assert contact.status == "imported"  # forged value never entered the platform

    # Repeated passes dedupe the conflict row.
    _, outcome2 = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome2.ignored == 1
    forged_rows = (
        (await db.execute(select(SyncConflict).where(SyncConflict.field == "send_status")))
        .scalars()
        .all()
    )
    assert len(forged_rows) == 1


async def test_deleted_row_detected_and_quarantined(db, base, fernet, pepper, clock) -> None:
    """A mapped row that disappears from the sheet is flagged deleted with a
    row_presence conflict; platform state for the contact is preserved."""
    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    mapping = await _bind(db, document, row_id="row-1", contact=contact)

    fake.delete_row("sheet-1", "Sheet1", "row-1")
    _, outcome = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome.deleted_mappings == 1
    await db.refresh(mapping)
    assert mapping.state == "deleted"
    assert (
        await db.scalar(select(SyncConflict).where(SyncConflict.field == "row_presence"))
        is not None
    )
    await db.refresh(contact)
    assert contact.status == "imported"  # platform state preserved


async def test_version_mismatch_quarantines_and_recovery(db, base, fernet, pepper, clock) -> None:
    """An external sheet edit between read and write ⇒ version mismatch ⇒
    quarantined conflict; the next import pass re-adopts the fresh revision and
    the export succeeds with the authoritative platform state."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    mapping = await _bind(db, document, row_id="row-1", contact=ctx.contact, outreach=ctx.outreach)

    fake.external_revise("sheet-1", "Sheet1", "row-1")  # human edits behind our back
    attempt = await engine.export_row(
        db, adapter=fake, document=document, mapping=mapping, fernet=fernet, clock=clock
    )
    await db.commit()
    assert attempt.result == "failed" and attempt.error_class == "version_mismatch"
    conflict = await db.scalar(select(SyncConflict).where(SyncConflict.field == "platform_version"))
    assert conflict is not None
    await db.refresh(document)
    assert document.sync_state == "conflict"

    # Human resolves platform_wins; the import pass re-adopts the row revision,
    # then the retry writes the authoritative state.
    await engine.resolve_conflict(
        db,
        conflict=conflict,
        resolution="platform_wins",
        resolved_by="user:owner",
        clock=clock,
        fernet=fernet,
        pepper=pepper,
    )
    await _sync_pass(db, base, fernet, pepper, clock, fake)  # re-adopts the fresh revision
    retry = await engine.export_row(
        db, adapter=fake, document=document, mapping=mapping, fernet=fernet, clock=clock
    )
    await db.commit()
    assert retry.result == "written"
    sheet_row = fake.sheets["sheet-1"]["Sheet1"]["row-1"]
    assert sheet_row["send_status"] == "SCHEDULED"


async def test_new_row_import_with_existing_dnc(db, base, fernet, pepper, clock) -> None:
    """A brand-new sheet row becomes a contact (provenance=sheets) and an
    already-set DNC flag suppresses before the contact can ever be sent."""
    fake = FakeSheets()
    document = await _setup(
        db,
        base,
        fake,
        cells={
            "email": "new.recruiter@acme.com",
            "name": "New Person",
            "do_not_contact": "1",
        },
    )
    _, outcome = await _sync_pass(db, base, fernet, pepper, clock, fake)
    await db.commit()
    assert outcome.new_contacts == 1 and outcome.dnc_applied == 1
    contact = await db.scalar(select(Contact).where(Contact.display_name == "New Person"))
    assert contact is not None and contact.source_type == "sheets"
    suppressed = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    assert suppressed is not None and suppressed.source == "sheet_dnc"
    mapping = await db.scalar(
        select(SpreadsheetRowMapping).where(SpreadsheetRowMapping.document_id == document.id)
    )
    assert mapping is not None and mapping.contact_id == contact.id


async def test_scheduler_beat_enqueues_sheet_sync(
    db, base, settings, fernet, pepper, clock
) -> None:
    """The hourly scheduler beat hands one job per tracked document to the
    sheet_sync queue (idempotency keys prevent duplicates)."""
    fake = FakeSheets()
    document = await _setup(
        db, base, fake, cells={"email": "recruiter@acme.com", "name": "Jane Doe"}
    )
    job = Job(
        queue="scheduler",
        payload={"beat": True},
        idempotency_key="beat-1",
        run_at=clock.now(),
        visible_at=clock.now(),
    )
    db.add(job)
    await db.commit()
    await handle_scheduler(db, job, settings=settings, send_provider=FakeProvider())
    await db.commit()
    sync_jobs = (await db.execute(select(Job).where(Job.queue == "sheet_sync"))).scalars().all()
    assert len(sync_jobs) == 1
    assert sync_jobs[0].payload["document_id"] == str(document.id)


@pytest.fixture
async def api_app(settings, db_factory) -> FastAPI:
    from app.main import create_app

    app = create_app(settings)
    app.state.session_factory = db_factory
    return app


@pytest.fixture
async def api(api_app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_sync_ui_register_run_resolve(db, base, fernet, pepper, clock, api) -> None:
    """Register a tracked sheet, enqueue a manual sync beat, and resolve a
    quarantined conflict through the UI — the platform value wins."""
    await import_csv(db, base, fernet, pepper, clock)
    contact = await db.scalar(select(Contact).where(Contact.display_name == "Jane Doe"))
    await db.commit()

    resp = await api.post(
        "/ui/sync/documents",
        data={
            "external_id": "sheet-ui",
            "title": "Recruiter tracker",
            "sheet_tab": "Sheet1",
            "header_map": "email=A,name=B,do_not_contact=G",
        },
    )
    assert resp.status_code == 303
    document = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == "sheet-ui")
    )
    assert document is not None
    assert document.header_map == {"email": "A", "name": "B", "do_not_contact": "G"}

    resp = await api.post(f"/ui/sync/documents/{document.id}/run")
    assert resp.status_code == 303
    job = await db.scalar(select(Job).where(Job.queue == "sheet_sync"))
    assert job is not None and job.payload["document_id"] == str(document.id)

    row = SpreadsheetRowMapping(
        document_id=document.id, external_row_id="r-77", contact_id=contact.id, state="active"
    )
    db.add(row)
    await db.flush()
    conflict = SyncConflict(
        document_id=document.id,
        row_mapping_id=row.id,
        field="email",
        sheet_value="jane.new@acme.com",
        platform_value="recruiter@acme.com",
    )
    db.add(conflict)
    await db.commit()

    resp = await api.post(
        f"/ui/sync/conflicts/{conflict.id}/resolve", data={"resolution": "platform_wins"}
    )
    assert resp.status_code == 303
    await db.refresh(conflict)
    assert conflict.resolution == "platform_wins"
    await db.refresh(contact)
    assert decrypt_str(fernet, contact.email_enc) == "recruiter@acme.com"

    resp = await api.get("/ui/sync")
    assert resp.status_code == 200
    assert "Recruiter tracker" in resp.text

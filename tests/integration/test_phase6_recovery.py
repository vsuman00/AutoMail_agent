"""Phase 6 recovery proofs — acceptance criterion 12 (ARCH §23):

a DB restore halts sending immediately and **resume is refused until the
reconciliation checklist is complete and an operator confirms it**. Reconciliation
never resends: unknown outcomes become reconcile jobs (ADR-007), cursors reset,
stale leases are released.
"""

import pytest
from sqlalchemy import select

from app.db.models import (
    Job,
    ProviderConnection,
    RecoveryRun,
    SafetyControl,
    SendAttempt,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SyncCursor,
)
from app.domain.states import FollowupState, OutreachState
from app.providers.fake import FakeProvider
from app.services import recovery_service, send_orchestrator
from app.services.recovery_service import RecoveryError
from app.services.send_orchestrator import GateError
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration, pytest.mark.failure]

ARCHIVE = "automail-20260818T030405Z.sql.gz.enc"


async def _begin(db, clock) -> RecoveryRun:
    run = await recovery_service.begin(
        db, source_archive=ARCHIVE, started_by="user:owner", clock=clock
    )
    await db.commit()
    return run


async def test_restore_halts_sending_and_blocks_resume(db, base, fernet, pepper, clock) -> None:
    """Criterion 12: after a restore the global halt is on, the send gate refuses,
    and resume is blocked while reconciliation is unconfirmed."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    run = await _begin(db, clock)

    halt = await db.scalar(select(SafetyControl).where(SafetyControl.scope == "global"))
    assert halt is not None and halt.halted is True
    assert halt.reason.startswith("db_restore:") and halt.set_by == "system:restore"

    provider = FakeProvider()
    with pytest.raises(GateError, match="safety_halt:global"):
        await send_orchestrator.execute_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    assert provider.calls == []  # nothing left the building

    blocking = await recovery_service.blocks_resume(db)
    assert blocking is not None and blocking.id == run.id

    with pytest.raises(RecoveryError, match="cannot resume before reconciliation"):
        await recovery_service.resume(db, run=run, operator="user:owner", clock=clock)
    await db.rollback()

    # The halt survived the refused resume.
    halt = await db.scalar(select(SafetyControl).where(SafetyControl.scope == "global"))
    assert halt is not None and halt.halted is True


async def test_confirm_refused_until_every_step_recorded(db, base, fernet, pepper, clock) -> None:
    run = await _begin(db, clock)
    assert recovery_service.missing_steps(run) == (
        recovery_service.STEP_PROVIDER,
        recovery_service.STEP_INBOUND,
        recovery_service.STEP_SHEETS,
        recovery_service.STEP_SCHEDULER,
    )
    with pytest.raises(RecoveryError, match="reconciliation incomplete"):
        await recovery_service.confirm(db, run=run, operator="user:owner", clock=clock)
    await db.rollback()


async def test_full_recovery_sequence_reconciles_everything(
    db, base, fernet, pepper, clock
) -> None:
    """halt → reconcile → confirm → resume. Reconciliation enqueues a Sent-folder
    lookup for the unknown outcome (never a resend), resyncs cursors and releases
    the leases a crash left behind."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)

    # A real unknown outcome (provider timed out mid-submit, ADR-007): the send
    # path records timeout_unknown and enqueues its own reconcile job.
    timeout_provider = FakeProvider(script={"acme.com": "timeout"})
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=timeout_provider, fernet=fernet, clock=clock
    )
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.PROVIDER_OUTCOME_UNKNOWN
    send_jobs_before = len(
        (await db.execute(select(Job).where(Job.queue == "send"))).scalars().all()
    )

    connection = ProviderConnection(
        user_id=base.user.id,
        provider="fake",
        scopes=[],
        refresh_token_ref="test",
        history_id="stale-cursor-42",
    )
    db.add(connection)
    sheet_conn = SpreadsheetConnection(user_id=base.user.id, provider="google_sheets")
    db.add(sheet_conn)
    await db.flush()
    document = SpreadsheetDocument(
        user_id=base.user.id,
        connection_id=sheet_conn.id,
        external_id="sheet-recovery",
        sheet_tab="Sheet1",
        header_map={"email": "A"},
        last_seen_revision="9",
        sync_state="idle",
    )
    db.add(document)
    await db.flush()
    db.add(SyncCursor(document_id=document.id, cursor="9"))
    stale_job = Job(
        queue="draft_qa",
        payload={"draft_id": str(ctx.draft.id)},
        idempotency_key="stale-lease-1",
        status="leased",
        lease_owner="dead-worker",
        run_at=clock.now(),
        visible_at=clock.now(),
    )
    db.add(stale_job)
    await db.commit()

    run = await _begin(db, clock)
    counts = await recovery_service.reconcile(db, run=run, clock=clock)
    await db.commit()

    assert counts["unknown_outcomes_enqueued"] == 1
    assert counts["connections_resynced"] >= 1
    assert counts["documents_reset"] == 1
    assert counts["leases_released"] == 1

    # Unknown outcome → a reconcile job carrying the attempt id (search Sent).
    recovery_job = await db.scalar(
        select(Job).where(
            Job.idempotency_key == f"job:reconcile:{ctx.outreach.id}:recovery:{run.id}"
        )
    )
    assert recovery_job is not None
    assert recovery_job.payload["outreach_id"] == str(ctx.outreach.id)
    attempt = await db.scalar(select(SendAttempt).where(SendAttempt.outreach_id == ctx.outreach.id))
    assert attempt is not None and recovery_job.payload["attempt_id"] == str(attempt.id)

    # Recovery never replays history into the send queue.
    send_jobs_after = len(
        (await db.execute(select(Job).where(Job.queue == "send"))).scalars().all()
    )
    assert send_jobs_after == send_jobs_before

    await db.refresh(connection)
    assert connection.history_id is None  # watermark resync
    await db.refresh(document)
    assert document.sync_state == "pending" and document.last_seen_revision is None
    cursor = await db.scalar(select(SyncCursor).where(SyncCursor.document_id == document.id))
    assert cursor is not None and cursor.cursor == ""
    await db.refresh(stale_job)
    assert stale_job.status == "queued" and stale_job.lease_owner is None
    beat = await db.scalar(select(Job).where(Job.queue == "scheduler"))
    assert beat is not None  # scheduler re-armed

    assert recovery_service.missing_steps(run) == ()
    await recovery_service.confirm(db, run=run, operator="user:owner", clock=clock)
    await db.commit()
    assert run.state == "reconciled" and run.confirmed_by == "user:owner"

    await recovery_service.resume(db, run=run, operator="user:owner", clock=clock)
    await db.commit()
    assert run.state == "resumed"
    halt = await db.scalar(select(SafetyControl).where(SafetyControl.scope == "global"))
    assert halt is not None and halt.halted is False
    assert await recovery_service.blocks_resume(db) is None


async def test_sending_resumes_only_after_confirmed_recovery(
    db, base, fernet, pepper, clock
) -> None:
    """The same outreach that the halt refused sends cleanly once the sequence is
    complete — the halt is the only thing that was standing in the way."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    run = await _begin(db, clock)

    provider = FakeProvider()
    with pytest.raises(GateError, match="safety_halt:global"):
        await send_orchestrator.execute_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    assert provider.calls == []

    await recovery_service.reconcile(db, run=run, clock=clock)
    await recovery_service.confirm(db, run=run, operator="user:owner", clock=clock)
    await recovery_service.resume(db, run=run, operator="user:owner", clock=clock)
    await db.commit()

    attempt = await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted" and len(provider.calls) == 1


async def test_reconcile_releases_stale_followup_claims(db, base, fernet, pepper, clock) -> None:
    from app.db.models import FollowupSchedule

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    schedule = FollowupSchedule(
        outreach_id=ctx.outreach.id,
        stage="followup_1",
        state=FollowupState.CLAIMED,
        due_at=clock.now(),
        claimed_by="dead-worker",
        lease_expires_at=clock.now(),
    )
    db.add(schedule)
    await db.commit()

    run = await _begin(db, clock)
    counts = await recovery_service.reconcile(db, run=run, clock=clock)
    await db.commit()
    assert counts["followups_unclaimed"] == 1
    await db.refresh(schedule)
    assert schedule.state == FollowupState.PLANNED and schedule.claimed_by is None


async def test_begin_is_idempotent(db, base, fernet, pepper, clock) -> None:
    """A repeated drill/restore must not stack halts or open two runs."""
    first = await _begin(db, clock)
    second = await _begin(db, clock)
    assert first.id == second.id
    runs = (await db.execute(select(RecoveryRun))).scalars().all()
    assert len(runs) == 1


async def test_abandoned_run_keeps_halt_and_stops_blocking(db, base, fernet, pepper, clock) -> None:
    run = await _begin(db, clock)
    await recovery_service.abandon(db, run=run, operator="user:owner", reason="drill only")
    await db.commit()
    assert run.state == "abandoned"
    assert await recovery_service.blocks_resume(db) is None  # no longer an open run
    halt = await db.scalar(select(SafetyControl).where(SafetyControl.scope == "global"))
    assert halt is not None and halt.halted is True  # abandoning never resumes sending

"""Restore recovery orchestration (ARCH §23; acceptance criterion 12).

The sequence is fixed and enforced, not advisory:

1. `begin()` — global halt (scope=global, reason `db_restore:<archive>`) and an open
   `recovery_run`. Every send is blocked by the gate from this moment.
2. `reconcile()` — provider sends re-checked (unknown outcomes enqueue reconcile
   jobs; the Sent folder is the source of truth, never a blind resend), inbound
   cursor resynced to a watermark, sheet cursors reset, scheduler state rebuilt
   (expired job leases requeued, stale follow-up claims released, beat re-armed).
   **History is never replayed into the send queue.**
3. `confirm()` — the operator confirms reconciliation; refuses while any required
   step is missing.
4. `resume()` — only now is the global halt cleared. `blocks_resume()` is what the
   controls UI checks, so "resume" cannot skip the drill.

Everything is audited; nothing here can be triggered by an agent.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    FollowupSchedule,
    Job,
    Outreach,
    ProviderConnection,
    RecoveryRun,
    SendAttempt,
    SpreadsheetDocument,
    SyncCursor,
)
from app.domain import audit, safety
from app.domain.states import FollowupState, OutreachState

STEP_HALT = "global_halt"
STEP_PROVIDER = "provider_sends_reconciled"
STEP_INBOUND = "inbound_cursor_resynced"
STEP_SHEETS = "sheet_cursors_reconciled"
STEP_SCHEDULER = "scheduler_state_rebuilt"

REQUIRED_STEPS: tuple[str, ...] = (
    STEP_HALT,
    STEP_PROVIDER,
    STEP_INBOUND,
    STEP_SHEETS,
    STEP_SCHEDULER,
)
OPEN_STATES = ("pending", "reconciled")
HALT_REASON_PREFIX = "db_restore"


class RecoveryError(RuntimeError):
    """Raised when the recovery sequence is violated (criterion 12)."""


async def open_run(session: AsyncSession) -> RecoveryRun | None:
    """The recovery run currently in flight, if any."""
    run: RecoveryRun | None = await session.scalar(
        select(RecoveryRun)
        .where(RecoveryRun.state.in_(OPEN_STATES))
        .order_by(RecoveryRun.started_at.desc())
        .limit(1)
    )
    return run


async def blocks_resume(session: AsyncSession) -> RecoveryRun | None:
    """The controls UI calls this before clearing a global halt. A run that is
    still `pending` (reconciliation unconfirmed) blocks resume — criterion 12."""
    run = await open_run(session)
    return run if run is not None and run.state == "pending" else None


def completed_steps(run: RecoveryRun) -> tuple[str, ...]:
    return tuple(str(entry.get("step")) for entry in run.steps or [])


def missing_steps(run: RecoveryRun) -> tuple[str, ...]:
    done = set(completed_steps(run))
    return tuple(step for step in REQUIRED_STEPS if step not in done)


async def begin(
    session: AsyncSession,
    *,
    source_archive: str,
    started_by: str,
    clock: Clock,
) -> RecoveryRun:
    """Halt globally and open the recovery checklist. Idempotent: an already-open
    run is returned untouched so a re-run of the drill can't double-halt."""
    existing = await open_run(session)
    if existing is not None:
        return existing
    await safety.set_halt(
        session,
        scope="global",
        scope_id=None,
        reason=f"{HALT_REASON_PREFIX}:{source_archive or 'unknown-archive'}",
        set_by="system:restore",
    )
    run = RecoveryRun(
        source_archive=source_archive,
        state="pending",
        steps=[],
        started_by=started_by,
    )
    session.add(run)
    await session.flush()
    await _record(session, run, STEP_HALT, {"reason": "global halt on restore"}, clock)
    await audit.record(
        session,
        actor=started_by,
        action="recovery.started",
        entity_type="recovery_run",
        entity_id=run.id,
        detail={"source_archive": source_archive},
    )
    return run


async def _record(
    session: AsyncSession,
    run: RecoveryRun,
    step: str,
    detail: dict[str, Any],
    clock: Clock,
) -> None:
    """Append-only step log (JSONB reassignment so SQLAlchemy sees the change)."""
    run.steps = [*(run.steps or []), {"step": step, "at": clock.now().isoformat(), **detail}]
    await session.flush()


async def record_step(
    session: AsyncSession,
    run: RecoveryRun,
    step: str,
    *,
    detail: dict[str, Any] | None = None,
    clock: Clock,
    actor: str = "system:restore",
) -> RecoveryRun:
    await _record(session, run, step, detail or {}, clock)
    await audit.record(
        session,
        actor=actor,
        action="recovery.step",
        entity_type="recovery_run",
        entity_id=run.id,
        detail={"step": step, **(detail or {})},
    )
    return run


async def reconcile(
    session: AsyncSession,
    *,
    run: RecoveryRun,
    clock: Clock,
    actor: str = "system:restore",
) -> dict[str, int]:
    """Do the mechanical reconciliation work and record each step.

    Nothing here sends: unknown outcomes become `reconcile` jobs that search the
    provider's Sent folder (ADR-007), cursors are reset so pollers re-derive their
    own watermark, and expired leases are requeued.
    """
    counts = {
        "unknown_outcomes_enqueued": 0,
        "connections_resynced": 0,
        "documents_reset": 0,
        "leases_released": 0,
        "followups_unclaimed": 0,
    }
    now = clock.now()

    # 1. Provider sends: every unknown outcome gets a reconcile job (never a resend).
    unknown = (
        (
            await session.execute(
                select(Outreach).where(
                    Outreach.state.in_(
                        [OutreachState.PROVIDER_OUTCOME_UNKNOWN, OutreachState.SENDING]
                    )
                )
            )
        )
        .scalars()
        .all()
    )
    for outreach in unknown:
        attempt = await session.scalar(
            select(SendAttempt)
            .where(SendAttempt.outreach_id == outreach.id)
            .order_by(SendAttempt.created_at.desc())
            .limit(1)
        )
        if attempt is None:
            continue
        result = await session.execute(
            pg_insert(Job)
            .values(
                queue="reconcile",
                payload={"outreach_id": str(outreach.id), "attempt_id": str(attempt.id)},
                idempotency_key=f"job:reconcile:{outreach.id}:recovery:{run.id}",
                correlation_id=outreach.id,
                run_at=now,
                visible_at=now,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        counts["unknown_outcomes_enqueued"] += int(getattr(result, "rowcount", 0) or 0)
    await record_step(
        session,
        run,
        STEP_PROVIDER,
        detail={"enqueued": counts["unknown_outcomes_enqueued"], "candidates": len(unknown)},
        clock=clock,
        actor=actor,
    )

    # 2. Inbound cursor: drop the stored historyId so the poller re-pins to "now"
    # (watermark resync — a restored cursor may point into an expired window).
    connections = (await session.execute(select(ProviderConnection))).scalars().all()
    for connection in connections:
        connection.history_id = None
        connection.last_poll_at = now
        counts["connections_resynced"] += 1
    await record_step(
        session,
        run,
        STEP_INBOUND,
        detail={"connections": counts["connections_resynced"]},
        clock=clock,
        actor=actor,
    )

    # 3. Sheet cursors: force a full re-read; platform state stays authoritative.
    documents = (await session.execute(select(SpreadsheetDocument))).scalars().all()
    for document in documents:
        document.sync_state = "pending"
        document.last_seen_revision = None
        counts["documents_reset"] += 1
    for cursor in (await session.execute(select(SyncCursor))).scalars().all():
        cursor.cursor = ""
    await record_step(
        session,
        run,
        STEP_SHEETS,
        detail={"documents": counts["documents_reset"]},
        clock=clock,
        actor=actor,
    )

    # 4. Scheduler state: release leases the crash left behind and re-arm the beat.
    leased = (await session.execute(select(Job).where(Job.status == "leased"))).scalars().all()
    for job in leased:
        job.status = "queued"
        job.lease_owner = None
        job.lease_expires_at = None
        job.visible_at = now
        counts["leases_released"] += 1
    claimed = (
        (
            await session.execute(
                select(FollowupSchedule).where(FollowupSchedule.state == FollowupState.CLAIMED)
            )
        )
        .scalars()
        .all()
    )
    for schedule in claimed:
        schedule.state = FollowupState.PLANNED
        schedule.claimed_by = None
        schedule.lease_expires_at = None
        counts["followups_unclaimed"] += 1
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
    await record_step(
        session,
        run,
        STEP_SCHEDULER,
        detail={
            "leases_released": counts["leases_released"],
            "followups_unclaimed": counts["followups_unclaimed"],
        },
        clock=clock,
        actor=actor,
    )
    return counts


async def confirm(
    session: AsyncSession,
    *,
    run: RecoveryRun,
    operator: str,
    clock: Clock,
    notes: str = "",
) -> RecoveryRun:
    """Operator confirmation. Refuses while any required step is missing."""
    if run.state == "resumed":
        raise RecoveryError("recovery already resumed")
    outstanding = missing_steps(run)
    if outstanding:
        raise RecoveryError(f"reconciliation incomplete: {','.join(outstanding)}")
    run.state = "reconciled"
    run.confirmed_by = operator
    run.reconciled_at = clock.now()
    if notes:
        run.notes = notes
    await audit.record(
        session,
        actor=operator,
        action="recovery.confirmed",
        entity_type="recovery_run",
        entity_id=run.id,
        detail={"steps": list(completed_steps(run))},
    )
    return run


async def resume(
    session: AsyncSession,
    *,
    run: RecoveryRun,
    operator: str,
    clock: Clock,
) -> RecoveryRun:
    """Clear the restore halt — only after confirmed reconciliation (criterion 12)."""
    if run.state != "reconciled":
        raise RecoveryError(
            "cannot resume before reconciliation is confirmed "
            f"(state={run.state}, missing={','.join(missing_steps(run)) or 'confirmation'})"
        )
    await safety.clear_halt(session, scope="global", scope_id=None, cleared_by=operator)
    run.state = "resumed"
    run.resumed_by = operator
    run.resumed_at = clock.now()
    await audit.record(
        session,
        actor=operator,
        action="recovery.resumed",
        entity_type="recovery_run",
        entity_id=run.id,
        detail={"source_archive": run.source_archive},
    )
    return run


async def abandon(
    session: AsyncSession, *, run: RecoveryRun, operator: str, reason: str
) -> RecoveryRun:
    """Close a drill/aborted restore without resuming sends (the halt stays)."""
    run.state = "abandoned"
    run.notes = reason
    await audit.record(
        session,
        actor=operator,
        action="recovery.abandoned",
        entity_type="recovery_run",
        entity_id=run.id,
        detail={"reason": reason},
    )
    return run


def checklist(run: RecoveryRun) -> list[dict[str, Any]]:
    """UI-friendly view: every required step with done/pending state."""
    done: dict[str, str] = {}
    for entry in run.steps or []:
        step = str(entry.get("step"))
        done.setdefault(step, str(entry.get("at", "")))
    return [
        {"step": step, "done": step in done, "at": done.get(step, "")} for step in REQUIRED_STEPS
    ]


async def recent_runs(session: AsyncSession, limit: int = 10) -> Sequence[RecoveryRun]:
    return (
        (
            await session.execute(
                select(RecoveryRun).order_by(RecoveryRun.started_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )

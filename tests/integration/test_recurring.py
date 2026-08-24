"""Recurring-beat proofs (Phase 3; DATA_MODEL §14).

- bootstrap seeds every standard beat, paused, exactly once;
- a due beat materializes exactly one job instance per tick;
- catch-up after downtime never bursts (one job + interval fast-forward);
- paused beats never materialize.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.clock import FrozenClock
from app.db.models import Job, RecurringJob
from app.workers.recurring import (
    STANDARD_BEATS,
    enable_beats,
    ensure_recurring_jobs,
    materialize_due_jobs,
)
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


def _clock_at(year=2026, month=8, day=24, hour=9):
    from datetime import UTC, datetime

    return FrozenClock(datetime(year, month, day, hour, tzinfo=UTC))


async def _schedule(db, name: str) -> RecurringJob:
    return (await db.scalars(select(RecurringJob).where(RecurringJob.job_name == name))).first()


async def test_recurring_bootstrap_seeds_paused_beats_once(db) -> None:
    clock = _clock_at()
    await ensure_recurring_jobs(db, now=clock.now())
    await db.commit()

    rows = (await db.scalars(select(RecurringJob))).all()
    assert {r.job_name for r in rows} == {b.job_name for b in STANDARD_BEATS}
    assert all(r.status == "paused" for r in rows)  # activation is explicit

    # Re-bootstrap repairs nothing that exists and adds no duplicates.
    await ensure_recurring_jobs(db, now=clock.now())
    await db.commit()
    assert len((await db.scalars(select(RecurringJob))).all()) == len(STANDARD_BEATS)


async def test_materializes_exactly_one_job_per_tick_then_waits(db) -> None:
    clock = _clock_at()
    await ensure_recurring_jobs(db, now=clock.now())  # operator bootstraps...
    assert await enable_beats(db, ["inbound_poll"], clock=clock) == 1  # ...then activates
    enqueued = await materialize_due_jobs(db, worker_id="w-a", clock=clock)
    assert enqueued == 1

    jobs = (await db.scalars(select(Job).where(Job.queue == "inbound"))).all()
    assert len(jobs) == 1
    assert jobs[0].payload["recurring_job"] == "inbound_poll"
    assert jobs[0].payload["schema_version"] == 1

    schedule = await _schedule(db, "inbound_poll")
    assert schedule.last_materialized_at is not None
    assert schedule.next_run_at > clock.now()  # advanced by one interval

    # Second pass before the next tick: nothing new.
    assert await materialize_due_jobs(db, worker_id="w-a", clock=clock) == 0
    assert len((await db.scalars(select(Job).where(Job.queue == "inbound"))).all()) == 1


async def test_catch_up_never_bursts_after_downtime(db) -> None:
    """A beat hours behind (laptop sleep) yields ONE job, then fast-forwards."""
    clock = _clock_at()
    await ensure_recurring_jobs(db, now=clock.now())
    await enable_beats(db, ["provider_reconcile"], clock=clock)
    await db.commit()

    schedule = await _schedule(db, "provider_reconcile")
    # Simulate 10 missed intervals.
    schedule.next_run_at = clock.now() - timedelta(seconds=schedule.interval_seconds * 10)
    await db.commit()

    stale_next_run = schedule.next_run_at
    enqueued = await materialize_due_jobs(db, worker_id="w-a", clock=clock)
    assert enqueued == 1  # one instance — not eleven

    await db.refresh(schedule)
    expected_missed = int(
        (clock.now() - stale_next_run).total_seconds() // schedule.interval_seconds
    )
    assert schedule.next_run_at == stale_next_run + timedelta(
        seconds=schedule.interval_seconds * (expected_missed + 1)
    )
    assert schedule.next_run_at > clock.now()


async def test_paused_beats_never_materialize(db) -> None:
    clock = _clock_at()
    await ensure_recurring_jobs(db, now=clock.now())
    await db.commit()

    assert await materialize_due_jobs(db, worker_id="w-a", clock=clock) == 0
    assert len((await db.scalars(select(Job))).all()) == 0

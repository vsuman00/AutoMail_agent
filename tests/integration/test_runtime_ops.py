"""Runtime-correctness proofs (Phase 3): lease renewal/reclaim + heartbeats.

- expired leases from crashed workers are reclaimed and requeued;
- live leases are never stolen, but can be renewed by their owner;
- worker heartbeats upsert liveness/readiness for health checks.
"""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.core.clock import FrozenClock
from app.db.models import Job, WorkerHeartbeat
from app.workers import runner
from app.workers.runner import reclaim_expired_leases, renew_lease, run_once, write_heartbeat
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


def _clock_at(year=2026, month=8, day=24, hour=9):
    from datetime import UTC, datetime

    return FrozenClock(datetime(year, month, day, hour, tzinfo=UTC))


async def test_expired_lease_is_reclaimed(db) -> None:
    clock = _clock_at()
    job = Job(
        queue="send",
        payload={},
        status="leased",
        lease_owner="worker-crashed",
        lease_expires_at=clock.now() - timedelta(seconds=1),
        idempotency_key="reclaim-1",
    )
    db.add(job)
    await db.commit()

    recovered = await reclaim_expired_leases(db, clock=clock)
    assert recovered == 1
    await db.refresh(job)
    assert job.status == "queued"
    assert job.last_error_code == "job.lease_lost"


async def test_live_lease_is_not_reclaimed_and_renewal_extends_it(db) -> None:
    clock = _clock_at()
    job = Job(
        queue="send",
        payload={},
        status="leased",
        lease_owner="worker-live",
        lease_expires_at=clock.now() + timedelta(seconds=60),
        attempts=1,
        idempotency_key="renew-1",
    )
    db.add(job)
    await db.commit()

    assert await reclaim_expired_leases(db, clock=clock) == 0

    ok = await renew_lease(db, job, worker_id="worker-live", clock=clock)
    assert ok is True
    assert job.lease_expires_at > clock.now() + timedelta(seconds=55)

    # A different worker cannot renew someone else's lease.
    stolen = await renew_lease(db, job, worker_id="worker-other", clock=clock)
    assert stolen is False


async def test_stale_worker_cannot_renew_reassigned_lease(db_factory) -> None:
    clock = _clock_at()
    async with db_factory() as session:
        job = Job(
            queue="send",
            payload={},
            status="leased",
            lease_owner="worker-a",
            lease_expires_at=clock.now() + timedelta(seconds=60),
            idempotency_key="renew-race-1",
        )
        session.add(job)
        await session.commit()
        job_id = job.id

    async with db_factory() as stale_session:
        stale_job = await stale_session.get(Job, job_id)
        assert stale_job is not None
        async with db_factory() as reclaimer_session:
            await reclaimer_session.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(lease_owner="worker-b", lease_expires_at=clock.now())
            )
            await reclaimer_session.commit()

        assert (
            await renew_lease(stale_session, stale_job, worker_id="worker-a", clock=clock) is False
        )

    async with db_factory() as verify_session:
        current = await verify_session.get(Job, job_id)
        assert current is not None and current.lease_owner == "worker-b"


async def test_run_once_stops_after_lease_loss(db_factory, monkeypatch) -> None:
    clock = _clock_at()
    async with db_factory() as session:
        session.add(
            Job(
                queue="send",
                payload={},
                run_at=clock.now(),
                visible_at=clock.now(),
                idempotency_key="lease-guard-1",
            )
        )
        await session.commit()

    monkeypatch.setattr(runner, "LEASE_SECONDS", 0.01)

    async def handler(session, job) -> None:
        async with db_factory() as other_session:
            await other_session.execute(
                update(Job).where(Job.id == job.id).values(lease_owner="worker-reclaimed")
            )
            await other_session.commit()
        await asyncio.sleep(0.03)
        await session.info["lease_guard"].assert_held()

    assert (
        await run_once(
            db_factory, "send", worker_id="worker-original", clock=clock, handler=handler
        )
        is True
    )

    async with db_factory() as session:
        job = await session.scalar(select(Job).where(Job.idempotency_key == "lease-guard-1"))
        assert job is not None and job.lease_owner == "worker-reclaimed"


async def test_heartbeat_upserts_liveness(db_factory) -> None:
    clock = _clock_at()
    await write_heartbeat(db_factory, worker_id="w-1", queues=["send"], clock=clock, ready=True)
    async with db_factory() as session:
        beat = await session.scalar(
            select(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == "w-1")
        )
        assert beat is not None
        assert beat.ready is True
        first_seen = beat.last_seen_at

    later = FrozenClock(clock.now() + timedelta(minutes=5))
    await write_heartbeat(db_factory, worker_id="w-1", queues=["send"], clock=later, ready=False)
    async with db_factory() as session:
        beat = await session.scalar(
            select(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == "w-1")
        )
        assert beat.ready is False  # readiness flips are visible to health checks
        assert beat.last_seen_at > first_seen  # single row, refreshed

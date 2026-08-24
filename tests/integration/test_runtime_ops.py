"""Runtime-correctness proofs (Phase 3): lease renewal/reclaim + heartbeats.

- expired leases from crashed workers are reclaimed and requeued;
- live leases are never stolen, but can be renewed by their owner;
- worker heartbeats upsert liveness/readiness for health checks.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.clock import FrozenClock
from app.db.models import Job, WorkerHeartbeat
from app.workers.runner import reclaim_expired_leases, renew_lease, write_heartbeat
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

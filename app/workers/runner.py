"""Postgres job runner (ADR-006): SKIP LOCKED claim, lease, backoff, DLQ.

Error classification (ARCH §19):
- PermanentJobError  → dead-letter immediately (policy/gate failures don't retry)
- RateLimitExceeded  → requeue at the next sending window
- anything else      → exponential backoff; DLQ after max_attempts
"""

import argparse
import asyncio
import logging
import random
import uuid
from collections.abc import Awaitable, Callable  # noqa: F401 — Callable used in run_forever
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.db.models import DeadLetterItem, Job, WorkerHeartbeat
from app.services.send_orchestrator import LeaseLostError, RateLimitExceeded

LEASE_SECONDS = 60

logger = logging.getLogger(__name__)

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


class PermanentJobError(RuntimeError):
    pass


class LeaseGuard:
    """Cooperative guard checked immediately before external side effects."""

    def __init__(self) -> None:
        self.lost = False

    async def assert_held(self) -> None:
        if self.lost:
            raise LeaseLostError("job lease lost")


async def _renew_loop(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    job_id: uuid.UUID,
    worker_id: str,
    clock: Clock,
    guard: LeaseGuard,
) -> None:
    while True:
        await asyncio.sleep(LEASE_SECONDS / 3)
        async with session_factory() as renewal_session:
            job = await renewal_session.get(Job, job_id)
            if job is None or not await renew_lease(
                renewal_session, job, worker_id=worker_id, clock=clock
            ):
                guard.lost = True
                return


def backoff(attempts: int) -> timedelta:
    base = min(5 * (2**attempts), 300)
    return timedelta(seconds=base + random.uniform(0, 1))


def next_window(now: datetime) -> datetime:
    tomorrow = (now + timedelta(days=1)).date()
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, 9, tzinfo=UTC)


async def claim_next(session: AsyncSession, queue: str, worker_id: str, clock: Clock) -> Job | None:
    now = clock.now()
    job = await session.scalar(
        select(Job)
        .where(
            Job.queue == queue,
            Job.status == "queued",
            Job.run_at <= now,
            Job.visible_at <= now,
        )
        .order_by(Job.run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "leased"
    job.lease_owner = worker_id
    job.lease_expires_at = now + timedelta(seconds=LEASE_SECONDS)
    job.attempts += 1
    await session.commit()
    return job


async def _dead_letter(session: AsyncSession, job: Job, error: str, clock: Clock) -> None:
    job.status = "dead"
    job.last_error_code = error[:100]
    entity = job.payload.get("outreach_id")
    session.add(
        DeadLetterItem(
            job_id=job.id,
            entity_id=uuid.UUID(entity) if entity else None,
            queue=job.queue,
            attempts=job.attempts,
            error_class=error[:100],
            redacted_detail=error[:500],
            first_failed_at=job.first_seen_at,
            last_failed_at=clock.now(),
            suggested_action="inspect, fix root cause, replay via controls (re-enters policy)",
        )
    )


async def run_once(
    session_factory: async_sessionmaker[AsyncSession],
    queue: str,
    *,
    worker_id: str,
    clock: Clock,
    handler: Handler,
) -> bool:
    async with session_factory() as session:
        job = await claim_next(session, queue, worker_id, clock)
        if job is None:
            return False
        guard = LeaseGuard()
        session.info["lease_guard"] = guard
        session.info["clock"] = clock
        renewal_task = asyncio.create_task(
            _renew_loop(
                session_factory,
                job_id=job.id,
                worker_id=worker_id,
                clock=clock,
                guard=guard,
            )
        )
        try:
            try:
                await handler(session, job)
            except LeaseLostError:
                await session.rollback()
                return True
            except PermanentJobError as exc:
                await _dead_letter(session, job, str(exc), clock)
            except RateLimitExceeded as exc:
                job.status = "queued"
                job.visible_at = (
                    (clock.now() + exc.retry_after) if exc.retry_after else next_window(clock.now())
                )
                job.last_error_code = "rate_limited"
            except Exception as exc:  # transient: backoff retry, then DLQ
                job.last_error_code = type(exc).__name__
                if job.attempts >= job.max_attempts:
                    await _dead_letter(session, job, f"exhausted:{type(exc).__name__}", clock)
                else:
                    job.status = "queued"
                    job.visible_at = clock.now() + backoff(job.attempts)
            else:
                if guard.lost:
                    await session.rollback()
                    return True
                job.status = "done"
            await session.commit()
            return True
        finally:
            renewal_task.cancel()
            try:
                await renewal_task
            except asyncio.CancelledError:
                pass


async def renew_lease(session: AsyncSession, job: Job, *, worker_id: str, clock: Clock) -> bool:
    """Renew the caller's lease on a job (long handlers call this periodically).

    Returns False when the lease was lost (crash/reclaim) — the handler must
    stop making side effects immediately.
    """
    now = clock.now()
    renewed_until = now + timedelta(seconds=LEASE_SECONDS)
    result = await session.execute(
        update(Job)
        .where(
            Job.id == job.id,
            Job.status == "leased",
            Job.lease_owner == worker_id,
            Job.lease_expires_at.is_not(None),
            Job.lease_expires_at > now,
        )
        .values(lease_expires_at=renewed_until)
    )
    renewed = bool(cast("CursorResult[Any]", result).rowcount or 0)
    if renewed:
        job.lease_expires_at = renewed_until
    await session.commit()
    return renewed


async def reclaim_expired_leases(session: AsyncSession, *, clock: Clock) -> int:
    """Requeue jobs whose worker crashed mid-flight (lease expired).

    Attempts are preserved so backoff/DLQ accounting stays truthful; the next
    claim picks them up. Returns how many jobs were recovered.
    """
    now = clock.now()
    result = await session.execute(
        update(Job)
        .where(
            Job.status == "leased",
            Job.lease_expires_at.is_not(None),
            Job.lease_expires_at <= now,
        )
        .values(status="queued", last_error_code="job.lease_lost")
    )
    await session.commit()
    return int(cast("CursorResult[Any]", result).rowcount or 0)


async def settle_worker_leases(session: AsyncSession, *, worker_id: str) -> int:
    """Graceful shutdown: requeue this worker's in-flight leases so another
    process picks them up immediately instead of waiting for expiry."""
    result = await session.execute(
        update(Job)
        .where(Job.status == "leased", Job.lease_owner == worker_id)
        .values(status="queued")
    )
    await session.commit()
    return int(cast("CursorResult[Any]", result).rowcount or 0)


async def write_heartbeat(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    worker_id: str,
    queues: list[str],
    clock: Clock,
    ready: bool = True,
    version: str = "",
    detail: dict[str, Any] | None = None,
) -> None:
    """Upsert this process's liveness/readiness row (DATA_MODEL §14)."""
    from app import __version__

    async with session_factory() as session:
        beat = await session.scalar(
            select(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id)
        )
        if beat is None:
            session.add(
                WorkerHeartbeat(
                    worker_id=worker_id,
                    process_role="worker",
                    version=version or __version__,
                    queues=queues,
                    started_at=clock.now(),
                    last_seen_at=clock.now(),
                    ready=ready,
                    detail=detail or {},
                )
            )
        else:
            beat.last_seen_at = clock.now()
            beat.ready = ready
            beat.queues = queues
            if detail is not None:
                beat.detail = detail
        await session.commit()


async def run_forever(
    session_factory: async_sessionmaker[AsyncSession],
    queues: list[str],
    *,
    clock: Clock,
    handler_for: Callable[[str], Handler],
    poll_interval: float = 0.5,
    stop_event: asyncio.Event | None = None,
    heartbeat_interval: float = 15.0,
) -> None:
    """Round-robin over queues; sleeps only when every queue is idle.

    Runtime-correctness behavior (Phase 3):
    - writes a liveness/readiness heartbeat on an interval;
    - periodically reclaims leases left by crashed workers;
    - materializes due recurring beats (no-burst catch-up);
    - stops claiming and settles its own leases when `stop_event` fires.
    """
    worker_id = f"worker-{'-'.join(queues)}-{uuid.uuid4().hex[:8]}"
    handlers = {q: handler_for(q) for q in queues}
    stop_event = stop_event or asyncio.Event()
    last_beat = 0.0

    await write_heartbeat(session_factory, worker_id=worker_id, queues=queues, clock=clock)

    while not stop_event.is_set():
        now = asyncio.get_running_loop().time()

        # Housekeeping beats (cheap; piggybacked between claim rounds).
        if now - last_beat >= heartbeat_interval:
            last_beat = now
            async with session_factory() as session:
                await reclaim_expired_leases(session, clock=clock)
            await _materialize_safe(session_factory, worker_id=worker_id, clock=clock)
            await write_heartbeat(session_factory, worker_id=worker_id, queues=queues, clock=clock)

        did_any = False
        for queue in queues:
            if stop_event.is_set():
                break
            did_any |= await run_once(
                session_factory,
                queue,
                worker_id=worker_id,
                clock=clock,
                handler=handlers[queue],
            )
        if not did_any and not stop_event.is_set():
            await asyncio.sleep(poll_interval)

    # Graceful shutdown: readiness false first, then hand back in-flight work.
    await write_heartbeat(
        session_factory, worker_id=worker_id, queues=queues, clock=clock, ready=False
    )
    async with session_factory() as session:
        await settle_worker_leases(session, worker_id=worker_id)


async def _materialize_safe(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    worker_id: str,
    clock: Clock,
) -> None:
    """Recurring-beat materialization that never kills the worker loop."""
    from app.workers.recurring import materialize_due_jobs

    try:
        async with session_factory() as session:
            await materialize_due_jobs(session, worker_id=worker_id, clock=clock)
    except Exception:  # pragma: no cover — observability hook for ops alerts
        logger.exception("recurring materialization failed; will retry next beat")


def main() -> None:  # pragma: no cover — process entrypoint
    from app.core.config import get_settings
    from app.db.session import make_engine, make_session_factory
    from app.providers.factory import build_provider
    from app.sync.adapter_factory import build_sheets_adapter
    from app.workers.handlers import build_handler

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--queues", default="send", help="comma-separated: send,inbound,reconcile,sheet_sync"
    )
    args = parser.parse_args()
    queues = [q.strip() for q in args.queues.split(",") if q.strip()]
    settings = get_settings()
    settings.assert_environment_rules()
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    provider = build_provider(settings)
    sheets_adapter = build_sheets_adapter(settings)

    def handler_for(queue: str) -> Handler:
        return build_handler(
            queue,
            settings,
            send_provider=provider,  # type: ignore[arg-type]
            inbound_provider=provider,  # type: ignore[arg-type]
            sheets_adapter=sheets_adapter,
        )

    async def _run() -> None:
        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        import signal

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:  # pragma: no cover — non-unix
                pass
        logger.info("worker starting; queues=%s", queues)
        await run_forever(
            factory,
            queues,
            clock=SystemClock(),
            handler_for=handler_for,
            stop_event=stop_event,
        )
        logger.info("worker stopped gracefully")

    asyncio.run(_run())


if __name__ == "__main__":  # pragma: no cover
    main()

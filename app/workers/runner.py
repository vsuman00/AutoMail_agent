"""Postgres job runner (ADR-006): SKIP LOCKED claim, lease, backoff, DLQ.

Error classification (ARCH §19):
- PermanentJobError  → dead-letter immediately (policy/gate failures don't retry)
- RateLimitExceeded  → requeue at the next sending window
- anything else      → exponential backoff; DLQ after max_attempts
"""

import argparse
import asyncio
import random
import uuid
from collections.abc import Awaitable, Callable  # noqa: F401 — Callable used in run_forever
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.db.models import DeadLetterItem, Job
from app.services.send_orchestrator import RateLimitExceeded

LEASE_SECONDS = 60

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


class PermanentJobError(RuntimeError):
    pass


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
        try:
            await handler(session, job)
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
            job.status = "done"
        await session.commit()
        return True


async def run_forever(
    session_factory: async_sessionmaker[AsyncSession],
    queues: list[str],
    *,
    clock: Clock,
    handler_for: Callable[[str], Handler],
    poll_interval: float = 0.5,
) -> None:
    """Round-robin over queues; sleeps only when every queue is idle."""
    worker_id = f"worker-{'-'.join(queues)}-{uuid.uuid4().hex[:8]}"
    handlers = {q: handler_for(q) for q in queues}
    while True:
        did_any = False
        for queue in queues:
            did_any |= await run_once(
                session_factory,
                queue,
                worker_id=worker_id,
                clock=clock,
                handler=handlers[queue],
            )
        if not did_any:
            await asyncio.sleep(poll_interval)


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

    asyncio.run(run_forever(factory, queues, clock=SystemClock(), handler_for=handler_for))


if __name__ == "__main__":  # pragma: no cover
    main()

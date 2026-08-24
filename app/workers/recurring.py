"""Durable recurring-job bootstrap & materialization (Phase 3; DATA_MODEL §14).

Beats are seeded ``paused`` so activating reply/follow-up automation is always
an explicit operator decision. Activation is one command:

    python -m app.workers.recurring --enable inbound,reconcile

Materialization policy (ARCH §19): at most ONE job instance is enqueued per
due schedule per pass, keyed ``recurring:<name>:<scheduled_epoch>`` so redelivery
cannot duplicate side effects. When a schedule falls behind (laptop sleep,
downtime), ``next_run_at`` fast-forwards by whole intervals — restarts never
create burst storms.
"""

import argparse
import asyncio
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.db.models import Job, RecurringJob

# Leader lease held while materializing a due schedule.
LEADER_SECONDS = 30


class Beat(NamedTuple):
    """A named recurring beat: which queue it feeds and how often."""

    job_name: str
    queue: str
    interval_seconds: int


# The standard self-hosted beats (DATA_MODEL §14 "bootstrap inbound poll,
# scheduler, sync and retention beats safely").
STANDARD_BEATS: tuple[Beat, ...] = (
    Beat("inbound_poll", "inbound", 60),
    Beat("provider_reconcile", "reconcile", 300),
    Beat("sheet_sync", "sheet_sync", 300),
    Beat("retention_sweep", "retention", 86_400),
)


async def ensure_recurring_jobs(
    session: AsyncSession,
    *,
    beats: tuple[Beat, ...] = STANDARD_BEATS,
    now: datetime | None = None,
) -> None:
    """Bootstrap/repair: every known beat has a durable row (paused by default).

    Existing rows are never overwritten — an operator's interval/status edits
    survive re-bootstrapping. Caller controls the transaction.
    """
    now = now or SystemClock().now()
    existing = {name for name in (await session.scalars(select(RecurringJob.job_name))).all()}
    for beat in beats:
        if beat.job_name in existing:
            continue
        session.add(
            RecurringJob(
                job_name=beat.job_name,
                queue=beat.queue,
                interval_seconds=beat.interval_seconds,
                status="paused",
                next_run_at=now,
            )
        )


async def enable_beats(
    session: AsyncSession, names: list[str], *, clock: Clock, enabled: bool = True
) -> int:
    """Activate/pause beats by name. Returns how many rows changed."""
    rows = (
        await session.scalars(select(RecurringJob).where(RecurringJob.job_name.in_(names)))
    ).all()
    for row in rows:
        row.status = "active" if enabled else "paused"
        if enabled:
            row.next_run_at = min(row.next_run_at, clock.now())
    await session.commit()
    return len(rows)


async def materialize_due_jobs(
    session: AsyncSession,
    *,
    worker_id: str,
    clock: Clock,
    beats: tuple[Beat, ...] = STANDARD_BEATS,
) -> int:
    """Enqueue exactly one instance per due, ACTIVE schedule; fast-forward.

    Uses SKIP LOCKED so concurrent workers cannot double-materialize. Returns
    the number of jobs enqueued.
    """
    await ensure_recurring_jobs(session, beats=beats, now=clock.now())
    now = clock.now()
    due = (
        await session.scalars(
            select(RecurringJob)
            .where(RecurringJob.status == "active", RecurringJob.next_run_at <= now)
            .order_by(RecurringJob.next_run_at)
            .with_for_update(skip_locked=True)
        )
    ).all()

    enqueued = 0
    for schedule in due:
        # Another worker still holds the leader lease for this schedule.
        if (
            schedule.leader_expires_at is not None
            and schedule.leader_expires_at > now
            and schedule.leader_owner != worker_id
        ):
            continue

        scheduled_for = schedule.next_run_at
        idempotency_key = f"recurring:{schedule.job_name}:{int(scheduled_for.timestamp())}"
        already = await session.scalar(select(Job.id).where(Job.idempotency_key == idempotency_key))
        if already is None:
            session.add(
                Job(
                    queue=schedule.queue,
                    payload={
                        "recurring_job": schedule.job_name,
                        "scheduled_for": scheduled_for.isoformat(),
                        "schema_version": 1,
                    },
                    status="queued",
                    idempotency_key=idempotency_key,
                    workspace_id=schedule.workspace_id,
                )
            )
            enqueued += 1

        # No-burst catch-up: skip whole missed intervals, never enqueue them.
        missed = int((now - scheduled_for).total_seconds() // schedule.interval_seconds)
        schedule.next_run_at = scheduled_for + timedelta(
            seconds=schedule.interval_seconds * (missed + 1)
        )
        schedule.last_materialized_at = now
        schedule.leader_owner = worker_id
        schedule.leader_expires_at = now + timedelta(seconds=LEADER_SECONDS)

    try:
        await session.commit()
    except IntegrityError:
        # Lost a concurrent insert race for the same idempotency key — the
        # other worker won; nothing to do.
        await session.rollback()
    return enqueued


async def _cli_enable(factory: async_sessionmaker[AsyncSession], names: str, clock: Clock) -> None:
    async with factory() as session:
        count = await enable_beats(session, [n.strip() for n in names.split(",")], clock=clock)
        print(f"{count} beat(s) updated")


def main() -> None:  # pragma: no cover — operator CLI
    parser = argparse.ArgumentParser(description="Enable/disable recurring beats")
    parser.add_argument("--enable", required=True, help="comma-separated beat names")
    args = parser.parse_args()

    from app.core.config import get_settings
    from app.db.session import make_engine, make_session_factory

    settings = get_settings()
    settings.assert_environment_rules()
    factory = make_session_factory(make_engine(settings))
    asyncio.run(_cli_enable(factory, args.enable, SystemClock()))


if __name__ == "__main__":
    main()

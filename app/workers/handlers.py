"""Queue handlers. Each is idempotent (ADR-006) and classifies its own errors."""

import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import SystemClock
from app.core.config import Settings
from app.core.crypto import get_fernet, get_pepper
from app.db.models import Job, ProviderConnection
from app.providers.base import EmailProvider, InboundProvider
from app.providers.fake import FakeProvider
from app.services import inbound_service, reconcile_service, send_orchestrator
from app.workers.runner import PermanentJobError

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


async def handle_send(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    provider: EmailProvider | None = None,
) -> None:
    outreach_id = uuid.UUID(job.payload["outreach_id"])
    provider = provider or FakeProvider()
    fernet = get_fernet(env=settings.env)
    allowlist = frozenset(settings.staging_allowlist) if settings.env == "staging" else None
    try:
        await send_orchestrator.execute_send(
            session,
            outreach_id=outreach_id,
            provider=provider,
            fernet=fernet,
            clock=SystemClock(),
            recipient_allowlist=allowlist,
        )
    except (send_orchestrator.GateError, send_orchestrator.UnknownOutcomeError) as exc:
        raise PermanentJobError(str(exc)) from exc
    # RateLimitExceeded propagates: the runner requeues per Retry-After / next window.


async def handle_inbound(
    session: AsyncSession,
    job: Job,
    *,
    settings: Settings,
    provider: InboundProvider,
) -> None:
    connection = await session.scalar(
        select(ProviderConnection).where(ProviderConnection.provider == provider.name)
    )
    if connection is None:
        raise PermanentJobError("provider_connection_missing")
    await inbound_service.poll_once(
        session,
        provider=provider,
        connection=connection,
        pepper=get_pepper(env=settings.env),
        clock=SystemClock(),
    )


async def handle_reconcile(
    session: AsyncSession,
    job: Job,
    *,
    provider: InboundProvider,
) -> None:
    outcome = await reconcile_service.reconcile_once(
        session, provider=provider, job=job, clock=SystemClock()
    )
    if outcome == "not_found_retry":
        raise RuntimeError("reconcile_pending")  # transient → backoff retry


def build_send_handler(settings: Settings, provider: EmailProvider | None = None) -> Handler:
    async def _handler(session: AsyncSession, job: Job) -> None:
        await handle_send(session, job, settings=settings, provider=provider)

    return _handler


def build_handler(
    queue: str,
    settings: Settings,
    *,
    send_provider: EmailProvider,
    inbound_provider: InboundProvider,
) -> Handler:
    async def _send(session: AsyncSession, job: Job) -> None:
        await handle_send(session, job, settings=settings, provider=send_provider)

    async def _inbound(session: AsyncSession, job: Job) -> None:
        await handle_inbound(session, job, settings=settings, provider=inbound_provider)

    async def _reconcile(session: AsyncSession, job: Job) -> None:
        await handle_reconcile(session, job, provider=inbound_provider)

    handlers: dict[str, Handler] = {
        "send": _send,
        "inbound": _inbound,
        "reconcile": _reconcile,
    }
    if queue not in handlers:
        raise ValueError(f"unknown queue: {queue}")
    return handlers[queue]

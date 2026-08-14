"""Queue handlers. Each is idempotent (ADR-006) and classifies its own errors."""

import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import SystemClock
from app.core.config import Settings
from app.core.crypto import get_fernet
from app.db.models import Job
from app.providers.base import EmailProvider
from app.providers.fake import FakeProvider
from app.services import send_orchestrator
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
    provider = provider or FakeProvider()  # dev default; Gmail adapter in Phase 2
    fernet = get_fernet(env=settings.env)
    try:
        await send_orchestrator.execute_send(
            session,
            outreach_id=outreach_id,
            provider=provider,
            fernet=fernet,
            clock=SystemClock(),
        )
    except (send_orchestrator.GateError, send_orchestrator.UnknownOutcomeError) as exc:
        raise PermanentJobError(str(exc)) from exc
    # RateLimitExceeded propagates: the runner requeues at the next window.


def build_send_handler(settings: Settings, provider: EmailProvider | None = None) -> Handler:
    async def _handler(session: AsyncSession, job: Job) -> None:
        await handle_send(session, job, settings=settings, provider=provider)

    return _handler

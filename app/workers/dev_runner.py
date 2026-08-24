"""Dev-mode inline job executor (no separate worker process needed).

When ``AUTOMAIL_ENV=dev`` the application auto-drains queued jobs after every
mutating HTTP request. This gives immediate feedback in the UI — sheet syncs,
draft QA, retention passes, DLQ replays, send jobs, and follow-ups all complete
before the response (or redirect) reaches the browser.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.providers.fake import FakeProvider
from app.sync.adapter_factory import build_sheets_adapter
from app.workers.handlers import Handler, build_handler
from app.workers.runner import run_once

logger = logging.getLogger(__name__)

# Max rounds before stopping to prevent runaway loops from self-enqueuing jobs.
MAX_DRAIN_ROUNDS = 5

DRAIN_QUEUES = [
    "campaign_prepare",
    "draft_qa",
    "sheet_sync",
    "send",
    "followup",
    "inbound",
    "reconcile",
    "scheduler",
    "retention",
]


def _build_handler(queue: str, settings: Settings) -> Handler:
    """Build a queue handler with fake/dev providers (all env=dev allows)."""
    provider = FakeProvider()
    sheets_adapter = build_sheets_adapter(settings)
    return build_handler(
        queue,
        settings,
        send_provider=provider,
        inbound_provider=provider,
        sheets_adapter=sheets_adapter,
    )


async def drain_jobs(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    clock: Clock | None = None,
) -> int:
    """Execute all queued & visible jobs inline using the standard runner engine."""
    clock = clock or SystemClock()
    total = 0
    handlers = {q: _build_handler(q, settings) for q in DRAIN_QUEUES}

    for _ in range(MAX_DRAIN_ROUNDS):
        drained_in_round = 0
        for queue in DRAIN_QUEUES:
            while await run_once(
                session_factory,
                queue,
                worker_id="dev-inline",
                clock=clock,
                handler=handlers[queue],
            ):
                drained_in_round += 1
                total += 1
        if drained_in_round == 0:
            break

    if total:
        logger.info("dev_runner: drained %d job(s) inline", total)
    return total

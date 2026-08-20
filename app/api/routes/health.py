"""Meta endpoints: liveness, operational metrics (ARCH §21), and alert evaluation.

`/api/metrics` keeps the Phase-4 draft-QA keys at the top level (existing scrapers
and tests depend on them) and adds the full Phase-6 snapshot: funnel, queue lag,
sync lag, delivery rates, LLM cost. `/api/alerts` returns the firing alert list.
"""

from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.db.models import AgentRun, MessageDraft
from app.observability import alerts as alerts_module
from app.observability import metrics as metrics_module

router = APIRouter(tags=["meta"])


@router.get("/healthz")
async def healthz(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    clock = request.app.state.clock
    return {
        "status": "ok",
        "env": settings.env,
        "version": request.app.version,
        "llm_mode": settings.llm_mode,
        "now": clock.now().isoformat(),
    }


async def draft_qa_metrics(request: Request) -> dict[str, float | int]:
    """QA rejection rate + agent-vs-deterministic mix + override rate (Phase 4 §2.6).
    All counters derive from `message_draft` / `agent_run` — no extra writes."""
    session = request.app.state.session_factory()
    async with session as db:
        total = int(await db.scalar(select(func.count()).select_from(MessageDraft)) or 0)
        rejected = int(
            await db.scalar(
                select(func.count())
                .select_from(MessageDraft)
                .where(MessageDraft.qa_status.startswith("rejected"))
            )
            or 0
        )
        agent = int(
            await db.scalar(
                select(func.count()).select_from(MessageDraft).where(MessageDraft.origin == "agent")
            )
            or 0
        )
        deterministic = int(
            await db.scalar(
                select(func.count())
                .select_from(MessageDraft)
                .where(MessageDraft.origin == "deterministic")
            )
            or 0
        )
        runs = int(await db.scalar(select(func.count()).select_from(AgentRun)) or 0)
    return {
        "drafts_total": total,
        "drafts_qa_rejected": rejected,
        "qa_rejection_rate": round(rejected / total, 4) if total else 0.0,
        "drafts_origin_agent": agent,
        "drafts_origin_deterministic": deterministic,
        "agent_runs_total": runs,
    }


@router.get("/metrics")
async def metrics(request: Request) -> dict[str, Any]:
    """Draft-QA keys (Phase 4) + the full operational snapshot (Phase 6)."""
    body: dict[str, Any] = dict(await draft_qa_metrics(request))
    settings = request.app.state.settings
    session = request.app.state.session_factory()
    async with session as db:
        snapshot = await metrics_module.snapshot(
            db, request.app.state.clock, daily_budget_usd=settings.llm_daily_budget_usd
        )
    body.update(snapshot.flat())
    return body


@router.get("/alerts")
async def alert_feed(request: Request) -> dict[str, Any]:
    """Firing alerts per ARCH §21 (advisory — halts are enforced in the gate)."""
    settings = request.app.state.settings
    clock = request.app.state.clock
    session = request.app.state.session_factory()
    async with session as db:
        snapshot = await metrics_module.snapshot(
            db, clock, daily_budget_usd=settings.llm_daily_budget_usd
        )
        firing = await alerts_module.evaluate(db, snapshot, clock)
    return {
        "count": len(firing),
        "critical": sum(1 for a in firing if a.severity == "critical"),
        "alerts": [a.as_dict() for a in firing],
    }

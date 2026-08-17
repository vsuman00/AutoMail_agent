"""Meta endpoints: liveness for the control plane + draft-QA metrics (Phase 4)."""

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from app.db.models import AgentRun, MessageDraft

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
async def metrics(request: Request) -> dict[str, float | int]:
    return await draft_qa_metrics(request)

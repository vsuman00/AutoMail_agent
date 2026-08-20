"""Operations dashboard (plan Phase 6; ARCH §21/§23).

One page for the operator: funnel, queue lag, sync lag, delivery rates, LLM cost,
firing alerts, and the restore-recovery checklist. The recovery actions here are the
only path that can clear a post-restore global halt, and they enforce the documented
order — reconcile → confirm → resume (acceptance criterion 12).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.routes.ui import ACTOR, Db, render
from app.db.models import RecoveryRun
from app.observability import alerts as alerts_module
from app.observability import metrics as metrics_module
from app.services import recovery_service, retention_service
from app.services.recovery_service import RecoveryError

router = APIRouter(tags=["ui-ops"])


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


@router.get("/ui/ops", response_class=HTMLResponse)
async def ops_dashboard(request: Request, db: Db) -> HTMLResponse:
    settings = request.app.state.settings
    clock = request.app.state.clock
    snapshot = await metrics_module.snapshot(
        db, clock, daily_budget_usd=settings.llm_daily_budget_usd
    )
    firing = await alerts_module.evaluate(db, snapshot, clock)
    run = await recovery_service.open_run(db)
    retention = await retention_service.pending_report(
        db,
        clock=clock,
        contact_days=settings.retention_contact_days,
        inbound_days=settings.retention_inbound_days,
    )
    return render(
        request,
        "ops.html",
        {
            "snapshot": snapshot,
            "alerts": [a.as_dict() for a in firing],
            "recovery": run,
            "checklist": recovery_service.checklist(run) if run else [],
            "missing": list(recovery_service.missing_steps(run)) if run else [],
            "runs": await recovery_service.recent_runs(db, limit=5),
            "retention": retention,
            "retention_policy": {
                "contact_days": settings.retention_contact_days,
                "inbound_days": settings.retention_inbound_days,
            },
        },
    )


@router.post("/ui/ops/retention/run")
async def run_retention_now(request: Request, db: Db) -> RedirectResponse:
    """Enqueue the retention pass (O3/O4). Keyed per day, so clicking twice is one
    job; the worker does the redaction so the request stays fast."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.db.models import Job

    clock = request.app.state.clock
    now = clock.now()
    await db.execute(
        pg_insert(Job)
        .values(
            queue="retention",
            payload={"day": now.date().isoformat(), "requested_by": ACTOR},
            idempotency_key=f"job:retention:{now.date().isoformat()}",
            run_at=now,
            visible_at=now,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    await db.commit()
    return _redirect("/ui/ops")


@router.post("/ui/ops/recovery/{run_id}/reconcile")
async def reconcile_recovery(request: Request, db: Db, run_id: uuid.UUID) -> RedirectResponse:
    """Run the mechanical reconciliation (provider outcomes, cursors, scheduler).
    Never sends and never replays history into the send queue (ARCH §23)."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None or run.state != "pending":
        return _redirect("/ui/ops")
    await recovery_service.reconcile(db, run=run, clock=request.app.state.clock, actor=ACTOR)
    await db.commit()
    return _redirect("/ui/ops")


@router.post("/ui/ops/recovery/{run_id}/confirm")
async def confirm_recovery(
    request: Request,
    db: Db,
    run_id: uuid.UUID,
    confirm: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """Operator confirmation — typed CONFIRM, refused while steps are missing."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None or confirm != "CONFIRM":
        return _redirect("/ui/ops")
    try:
        await recovery_service.confirm(
            db, run=run, operator=ACTOR, clock=request.app.state.clock, notes=notes
        )
    except RecoveryError:
        await db.rollback()
        return _redirect("/ui/ops")
    await db.commit()
    return _redirect("/ui/ops")


@router.post("/ui/ops/recovery/{run_id}/resume")
async def resume_after_recovery(
    request: Request,
    db: Db,
    run_id: uuid.UUID,
    confirm: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """Clear the restore halt. Refused unless reconciliation was confirmed first
    (acceptance criterion 12) — the refusal leaves the halt in place."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None or confirm != "RESUME":
        return _redirect("/ui/ops")
    try:
        await recovery_service.resume(db, run=run, operator=ACTOR, clock=request.app.state.clock)
    except RecoveryError:
        await db.rollback()
        return _redirect("/ui/ops")
    await db.commit()
    return _redirect("/ui/ops")

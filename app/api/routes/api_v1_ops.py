"""Operations JSON API (`/api/v1/ops*`) — metrics snapshot, firing alerts,
recovery checklist, retention report. Mirrors ui_ops (plan Phase 6; ARCH §21/§23)."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api import serializers as json
from app.api.routes.ui import ACTOR, Db
from app.db.models import Job, RecoveryRun
from app.observability import alerts as alerts_module
from app.observability import metrics as metrics_module
from app.services import recovery_service, retention_service
from app.services.recovery_service import RecoveryError

router = APIRouter(tags=["api-v1-ops"])


class RecoveryConfirmBody(BaseModel):
    confirm: str = ""
    notes: str = ""


class RecoveryResumeBody(BaseModel):
    confirm: str = ""


@router.get("/ops")
async def ops_state(request: Request, db: Db) -> dict[str, Any]:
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
    return {
        "metrics": snapshot.flat(),
        "alerts": [a.as_dict() for a in firing],
        "recovery": json.recovery_run_json(run) if run is not None else None,
        "checklist": recovery_service.checklist(run) if run is not None else [],
        "missing": list(recovery_service.missing_steps(run)) if run is not None else [],
        "runs": [
            json.recovery_run_json(r) for r in await recovery_service.recent_runs(db, limit=5)
        ],
        "retention": retention,
        "retention_policy": {
            "contact_days": settings.retention_contact_days,
            "inbound_days": settings.retention_inbound_days,
        },
    }


@router.post("/ops/retention/run")
async def run_retention_now(request: Request, db: Db) -> dict[str, Any]:
    """Enqueue the retention pass (O3/O4). Keyed per day — clicking twice is one
    job; the worker does the redaction so the request stays fast."""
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
    return {"ok": True}


@router.post("/ops/recovery/{run_id}/reconcile")
async def reconcile_recovery(request: Request, db: Db, run_id: uuid.UUID) -> dict[str, Any]:
    """Mechanical reconciliation (provider outcomes, cursors, scheduler). Never
    sends and never replays history into the send queue (ARCH §23)."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="recovery run not found")
    if run.state != "pending":
        raise HTTPException(status_code=409, detail=f"run is {run.state}, not pending")
    await recovery_service.reconcile(db, run=run, clock=request.app.state.clock, actor=ACTOR)
    await db.commit()
    return {"ok": True, "state": run.state}


@router.post("/ops/recovery/{run_id}/confirm")
async def confirm_recovery(
    request: Request, db: Db, run_id: uuid.UUID, body: RecoveryConfirmBody
) -> dict[str, Any]:
    """Operator confirmation — typed CONFIRM, refused while steps are missing."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="recovery run not found")
    if body.confirm != "CONFIRM":
        raise HTTPException(status_code=400, detail="type CONFIRM to confirm reconciliation")
    try:
        await recovery_service.confirm(
            db, run=run, operator=ACTOR, clock=request.app.state.clock, notes=body.notes
        )
    except RecoveryError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc) or "recovery_confirm_refused") from exc
    await db.commit()
    return {"ok": True, "state": run.state}


@router.post("/ops/recovery/{run_id}/resume")
async def resume_after_recovery(
    request: Request, db: Db, run_id: uuid.UUID, body: RecoveryResumeBody
) -> dict[str, Any]:
    """Clear the restore halt. Refused unless reconciliation was confirmed first
    (acceptance criterion 12) — the refusal leaves the halt in place."""
    run: RecoveryRun | None = await db.get(RecoveryRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="recovery run not found")
    if body.confirm != "RESUME":
        raise HTTPException(status_code=400, detail="type RESUME to clear the restore halt")
    try:
        await recovery_service.resume(db, run=run, operator=ACTOR, clock=request.app.state.clock)
    except RecoveryError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc) or "recovery_resume_refused") from exc
    await db.commit()
    return {"ok": True, "state": run.state}

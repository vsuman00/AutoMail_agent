"""Safety controls JSON API (`/api/v1/controls*`) — halts, dead-letter queue, and
paused-review threads (ARCH §14/§15; ADR-014).

The policy-heavy mutations (paused-thread resolution, DLQ replay) delegate to the
same handlers the Jinja UI uses, so behavior can never drift between the two UIs.
"""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.api import serializers as json
from app.api.routes.ui import (
    ACTOR,
    Db,
    FernetDep,
    _fernet,
    audit_halt,
    replay_dlq,
    resolve_paused,
)
from app.core.crypto import decrypt_str
from app.db.models import (
    ConversationThread,
    DeadLetterItem,
    InboundMessage,
    SafetyControl,
    SendingIdentity,
)
from app.domain import audit, safety
from app.services import recovery_service

router = APIRouter(tags=["api-v1-controls"])


class HaltBody(BaseModel):
    scope: str = "global"
    scope_id: uuid.UUID | None = None
    reason: str = "manual halt"


class ResumeBody(BaseModel):
    scope: str = "global"
    scope_id: uuid.UUID | None = None
    confirm: str = ""


class PausedResolveBody(BaseModel):
    action: str  # mark_replied | mark_unsubscribe | ignore


@router.get("/controls")
async def controls_state(request: Request, db: Db) -> dict[str, Any]:
    controls_rows = (await db.execute(select(SafetyControl))).scalars().all()
    dlq_rows = (
        (await db.execute(select(DeadLetterItem).where(DeadLetterItem.state == "open")))
        .scalars()
        .all()
    )
    identities = (await db.execute(select(SendingIdentity))).scalars().all()
    paused_threads = (
        (
            await db.execute(
                select(ConversationThread).where(ConversationThread.state == "paused_review")
            )
        )
        .scalars()
        .all()
    )
    paused_detail: list[dict[str, Any]] = []
    for thread in paused_threads:
        latest: InboundMessage | None = await db.scalar(
            select(InboundMessage)
            .where(InboundMessage.conversation_thread_id == thread.id)
            .order_by(InboundMessage.received_at.desc())
            .limit(1)
        )
        paused_detail.append(json.paused_thread_json(thread, latest))
    fernet = _fernet(request)
    return {
        "controls": [json.safety_control_json(c) for c in controls_rows],
        "dlq": [json.dlq_item_json(i) for i in dlq_rows],
        "identities": [json.identity_json(i, decrypt_str(fernet, i.email_enc)) for i in identities],
        "paused": paused_detail,
    }


@router.post("/controls/halt")
async def halt(db: Db, body: HaltBody) -> dict[str, Any]:
    if body.scope not in ("global", "identity", "campaign"):
        raise HTTPException(status_code=400, detail="scope must be global|identity|campaign")
    await safety.set_halt(
        db, scope=body.scope, scope_id=body.scope_id, reason=body.reason, set_by=ACTOR
    )
    await audit_halt(db, body.scope, body.reason)
    await db.commit()
    return {"ok": True}


@router.post("/controls/resume")
async def resume(db: Db, body: ResumeBody) -> dict[str, Any]:
    """ADR-014: resume requires typing RESUME. Criterion 12: after a DB restore a
    global resume is refused until recovery is reconciled + confirmed — the halt
    stays and the refusal is audited."""
    if body.confirm != "RESUME":
        raise HTTPException(status_code=400, detail="type RESUME to confirm")
    if body.scope == "global":
        blocking = await recovery_service.blocks_resume(db)
        if blocking is not None:
            await audit.record(
                db,
                actor=ACTOR,
                action="safety.resume_refused",
                entity_type="recovery_run",
                entity_id=blocking.id,
                detail={
                    "reason": "restore_reconciliation_incomplete",
                    "missing": list(recovery_service.missing_steps(blocking)),
                },
            )
            await db.commit()
            raise HTTPException(
                status_code=409,
                detail={
                    "reason": "restore_reconciliation_incomplete",
                    "missing": list(recovery_service.missing_steps(blocking)),
                },
            )
    cleared = await safety.clear_halt(
        db, scope=body.scope, scope_id=body.scope_id, cleared_by=ACTOR
    )
    await db.commit()
    return {"ok": True, "cleared": cleared}


@router.post("/controls/paused/{thread_id}/resolve")
async def resolve_paused_thread(
    request: Request, db: Db, fernet: FernetDep, thread_id: uuid.UUID, body: PausedResolveBody
) -> dict[str, Any]:
    """Delegates to the Jinja-UI handler (same attribution + suppression logic);
    the redirect it returns is discarded — the JSON client re-reads /controls."""
    if body.action not in ("mark_replied", "mark_unsubscribe", "ignore"):
        raise HTTPException(
            status_code=400, detail="action must be mark_replied|mark_unsubscribe|ignore"
        )
    thread = await db.get(ConversationThread, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    if thread.state != "paused_review":
        raise HTTPException(status_code=409, detail="thread is not paused_review")
    if body.action != "ignore" and thread.outreach_id is None:
        raise HTTPException(status_code=409, detail="no outreach to attribute — only ignore")
    await resolve_paused(request, db, fernet, thread_id, body.action)
    return {"ok": True}


@router.post("/controls/dlq/{item_id}/replay")
async def replay_dlq_item(request: Request, db: Db, item_id: uuid.UUID) -> dict[str, Any]:
    """Explicit replay: the dead job is re-created under a new idempotency key and
    RE-ENTERS POLICY — the handler re-runs the full gate tx. Same handler as the UI."""
    item = await db.get(DeadLetterItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="dead-letter item not found")
    if item.state != "open":
        raise HTTPException(status_code=409, detail=f"item is {item.state}, not open")
    await replay_dlq(request, db, item_id)
    refreshed = await db.get(DeadLetterItem, item_id)
    return {"ok": True, "state": refreshed.state if refreshed is not None else "replayed"}

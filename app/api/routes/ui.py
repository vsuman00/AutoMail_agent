"""Control-plane UI (Jinja + HTMX). All mutating actions are plain POST forms
that redirect (303) — they work with JavaScript disabled; HTMX only enhances."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import get_fernet, get_pepper
from app.db.models import (
    Campaign,
    Contact,
    DeadLetterItem,
    DeliveryEvent,
    Outreach,
    SafetyControl,
    SuppressionEntry,
)
from app.services import import_service

router = APIRouter(tags=["ui"])


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


Db = Annotated[AsyncSession, Depends(_session)]


def _fernet(request: Request) -> Fernet:
    return get_fernet(env=request.app.state.settings.env)


FernetDep = Annotated[Fernet, Depends(_fernet)]
ACTOR = "user:owner"


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def render(
    request: Request, template: str, context: dict[str, Any], *, status_code: int = 200
) -> HTMLResponse:
    """Single typed wrapper — Starlette's TemplateResponse is typed as Any."""
    response: HTMLResponse = request.app.state.templates.TemplateResponse(
        request, template, context, status_code=status_code
    )
    return response


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: Db) -> HTMLResponse:
    async def count(model: Any) -> int:
        return int(await db.scalar(select(func.count()).select_from(model)) or 0)

    ctx = {
        "contacts": await count(Contact),
        "campaigns": await count(Campaign),
        "drafts_pending": int(
            await db.scalar(
                select(func.count())
                .select_from(Outreach)
                .where(Outreach.state == "READY_FOR_REVIEW")
            )
            or 0
        ),
        "sends": await count(DeliveryEvent),
        "suppressions": await count(SuppressionEntry),
        "halts": int(
            await db.scalar(
                select(func.count())
                .select_from(SafetyControl)
                .where(SafetyControl.halted.is_(True))
            )
            or 0
        ),
        "dlq_open": int(
            await db.scalar(
                select(func.count())
                .select_from(DeadLetterItem)
                .where(DeadLetterItem.state == "open")
            )
            or 0
        ),
    }
    return render(request, "dashboard.html", ctx)


@router.get("/ui/import", response_class=HTMLResponse)
async def import_form(request: Request) -> HTMLResponse:
    return render(request, "import.html", {})


@router.post("/ui/import", response_class=HTMLResponse)
async def import_upload(
    request: Request, db: Db, fernet: FernetDep, file: UploadFile
) -> HTMLResponse:
    """Validate the upload before parsing (size / extension / MIME / content sniff,
    ARCH §22) and cap the row count. Rejections re-render the form with a reason
    code and HTTP 400 — nothing is written."""
    from fastapi import HTTPException

    from app.core.uploads import UploadRejected, validate_upload
    from app.db.models import UserAccount

    settings = request.app.state.settings
    content = await file.read()
    filename = file.filename or "upload"
    try:
        check = validate_upload(
            filename=filename,
            content=content,
            content_type=file.content_type,
            max_bytes=settings.max_upload_bytes,
        )
    except UploadRejected as exc:
        return render(
            request,
            "import.html",
            {"error": f"upload rejected: {exc.reason}", "detail": exc.detail},
            status_code=400,
        )

    user = await db.scalar(select(UserAccount.id).limit(1))  # single-user deployment
    if user is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")
    try:
        summary = await import_service.run_import(
            db,
            user_id=user,
            filename=filename,
            content=content,
            source_type=check.source_type,
            clock=request.app.state.clock,
            fernet=fernet,
            pepper=get_pepper(env=settings.env),
            max_rows=settings.max_import_rows,
        )
    except UploadRejected as exc:
        await db.rollback()
        return render(
            request,
            "import.html",
            {"error": f"upload rejected: {exc.reason}", "detail": exc.detail},
            status_code=400,
        )
    await db.commit()
    return render(request, "import_result.html", {"s": summary})


@router.get("/ui/controls", response_class=HTMLResponse)
async def controls(request: Request, db: Db) -> HTMLResponse:
    from app.db.models import ConversationThread, InboundMessage, SendingIdentity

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
        paused_detail.append({"thread": thread, "latest": latest})
    return render(
        request,
        "controls.html",
        {
            "controls": controls_rows,
            "dlq": dlq_rows,
            "identities": identities,
            "paused": paused_detail,
        },
    )


@router.post("/ui/controls/halt")
async def halt(
    request: Request,
    db: Db,
    scope: Annotated[str, Form()] = "global",
    scope_id: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "manual halt",
) -> RedirectResponse:
    from app.domain import safety

    parsed_scope_id = uuid.UUID(scope_id) if scope_id else None
    await safety.set_halt(db, scope=scope, scope_id=parsed_scope_id, reason=reason, set_by=ACTOR)
    await audit_halt(db, scope, reason)
    await db.commit()
    return _redirect("/ui/controls")


async def audit_halt(db: AsyncSession, scope: str, reason: str) -> None:
    from app.domain import audit

    await audit.record(
        db,
        actor=ACTOR,
        action="safety.halt",
        entity_type="safety_control",
        entity_id=uuid.uuid5(uuid.NAMESPACE_URL, f"automail:{scope}"),
        detail={"scope": scope, "reason": reason},
    )


@router.post("/ui/controls/resume")
async def resume(
    request: Request,
    db: Db,
    scope: Annotated[str, Form()] = "global",
    scope_id: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """ADR-014: resume requires typing RESUME. Criterion 12: after a DB restore a
    global resume is refused until the recovery checklist is reconciled and
    confirmed by the operator — the halt stays and the refusal is audited."""
    from app.domain import safety
    from app.services import recovery_service

    if confirm != "RESUME":
        return _redirect("/ui/controls")
    if scope == "global":
        blocking = await recovery_service.blocks_resume(db)
        if blocking is not None:
            from app.domain import audit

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
            return _redirect("/ui/ops")  # the checklist lives there
    await safety.clear_halt(
        db,
        scope=scope,
        scope_id=uuid.UUID(scope_id) if scope_id else None,
        cleared_by=ACTOR,
    )
    await db.commit()
    return _redirect("/ui/controls")


@router.post("/ui/controls/paused/{thread_id}/resolve")
async def resolve_paused(
    request: Request,
    db: Db,
    fernet: FernetDep,
    thread_id: uuid.UUID,
    action: Annotated[str, Form()],
) -> RedirectResponse:
    """Human resolution of a paused_review thread (ARCH §15 item 4; D19/D20).
    mark_replied: confirms attribution → REPLIED + cancel follow-ups.
    mark_unsubscribe: attribution + suppression → DO_NOT_CONTACT.
    ignore: close the thread; outreach untouched."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.db.models import CampaignContact, Contact, ConversationThread, SuppressionEntry
    from app.domain import audit
    from app.domain.states import FollowupState, OutreachState
    from app.services import followup_service

    thread: ConversationThread | None = await db.get(ConversationThread, thread_id)
    if thread is None or thread.state != "paused_review":
        return _redirect("/ui/controls")
    if action == "ignore":
        thread.state = "closed"
        await audit.record(
            db,
            actor=ACTOR,
            action="paused_review.ignored",
            entity_type="conversation_thread",
            entity_id=thread.id,
        )
        await db.commit()
        return _redirect("/ui/controls")

    if thread.outreach_id is None:
        # No candidate to attribute to — only `ignore` is available.
        return _redirect("/ui/controls")

    outreach: Outreach | None = await db.get(Outreach, thread.outreach_id)
    if outreach is None:
        thread.state = "closed"
        await db.commit()
        return _redirect("/ui/controls")

    if action == "mark_replied":
        outreach.state = OutreachState.REPLIED
        await followup_service.cancel_all(db, outreach.id, FollowupState.CANCELLED_REPLY, ACTOR)
        thread.state = "active"
        recorded_action = "paused_review.confirmed_reply"
    elif action == "mark_unsubscribe":
        outreach.state = OutreachState.DO_NOT_CONTACT
        member = await db.get(CampaignContact, outreach.campaign_contact_id)
        contact = await db.get(Contact, member.contact_id) if member else None
        if contact is not None:
            await db.execute(
                pg_insert(SuppressionEntry)
                .values(
                    email_hash=contact.normalized_email_hash,
                    scope="email",
                    reason="unsubscribe",
                    source="paused_review_resolution",
                    created_by=ACTOR,
                )
                .on_conflict_do_nothing(
                    index_elements=["email_hash"],
                    index_where=text("active"),
                )
            )
        await followup_service.cancel_all(
            db, outreach.id, FollowupState.CANCELLED_UNSUBSCRIBE, ACTOR
        )
        thread.state = "active"
        recorded_action = "paused_review.confirmed_unsubscribe"
    else:
        return _redirect("/ui/controls")

    await audit.record(
        db,
        actor=ACTOR,
        action=recorded_action,
        entity_type="conversation_thread",
        entity_id=thread.id,
        detail={"outreach_id": str(outreach.id)},
    )
    await db.commit()
    return _redirect("/ui/controls")


@router.post("/ui/controls/dlq/{item_id}/replay")
async def replay_dlq(request: Request, db: Db, item_id: uuid.UUID) -> RedirectResponse:
    """Explicit replay (plan Phase 3 §1.6): the dead job is re-created under a new
    idempotency key and RE-ENTERS POLICY — the handler re-runs the full gate tx."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.db.models import Job
    from app.domain import audit

    item: DeadLetterItem | None = await db.get(DeadLetterItem, item_id)
    if item is None or item.state != "open":
        return _redirect("/ui/controls")
    job: Job | None = await db.get(Job, item.job_id)
    if job is None:
        item.state = "discarded"
        item.suggested_action = "source job missing — cannot replay"
        await db.commit()
        return _redirect("/ui/controls")
    attempt = item.attempts + 1
    await db.execute(
        pg_insert(Job)
        .values(
            queue=job.queue,
            payload=job.payload,
            idempotency_key=f"dlq-replay:{item.id}:{attempt}",
            correlation_id=job.correlation_id,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    item.state = "replayed"
    item.suggested_action = f"replayed (attempt {attempt}) — re-enters policy"
    await audit.record(
        db,
        actor=ACTOR,
        action="dlq.replayed",
        entity_type="dead_letter_item",
        entity_id=item.id,
        detail={"queue": job.queue, "attempt": attempt},
    )
    await db.commit()
    return _redirect("/ui/controls")

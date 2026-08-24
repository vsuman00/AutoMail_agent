"""Draft review UI (ARCH §12 step 6): queue → detail → approve/reject."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.api.routes.ui import ACTOR, Db, _fernet, render
from app.core.crypto import decrypt_str
from app.db.models import (
    Approval,
    AuditEvent,
    CampaignContact,
    CandidateClaim,
    Contact,
    DraftClaimReference,
    MessageDraft,
    Outreach,
    SendAttempt,
)
from app.services import approval_service, followup_service
from app.services.approval_service import ApprovalError

router = APIRouter(tags=["ui-drafts"])


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


@router.get("/ui/drafts", response_class=HTMLResponse)
async def review_queue(request: Request, db: Db) -> HTMLResponse:
    rows = (
        await db.execute(
            select(MessageDraft, Outreach, Contact)
            .join(Outreach, MessageDraft.outreach_id == Outreach.id)
            .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
            .join(Contact, CampaignContact.contact_id == Contact.id)
            .where(
                Outreach.state.in_(
                    [
                        "READY_FOR_REVIEW",
                        "APPROVED",
                        "FOLLOWUP_READY_FOR_REVIEW",
                        "FOLLOWUP_APPROVED",
                    ]
                )
            )
            .order_by(MessageDraft.created_at.desc())
        )
    ).all()
    fernet = _fernet(request)
    items = [
        {
            "draft": draft,
            "outreach": outreach,
            "contact": contact,
            "subject": decrypt_str(fernet, draft.subject_enc),
        }
        for draft, outreach, contact in rows
    ]
    return render(request, "drafts.html", {"items": items})


@router.get("/ui/drafts/{draft_id}", response_class=HTMLResponse)
async def draft_detail(request: Request, db: Db, draft_id: uuid.UUID) -> HTMLResponse:
    draft = await db.get(MessageDraft, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="draft not found")
    outreach = await db.get(Outreach, draft.outreach_id)
    member = await db.get(CampaignContact, outreach.campaign_contact_id) if outreach else None
    contact = await db.get(Contact, member.contact_id) if member else None
    if outreach is None or contact is None:
        raise HTTPException(status_code=404, detail="broken draft chain")
    fernet = _fernet(request)
    claim_ids = (
        (
            await db.execute(
                select(DraftClaimReference.claim_id).where(DraftClaimReference.draft_id == draft.id)
            )
        )
        .scalars()
        .all()
    )
    claims = [await db.get(CandidateClaim, cid) for cid in claim_ids]
    return render(
        request,
        "draft_detail.html",
        {
            "draft": draft,
            "outreach": outreach,
            "contact": contact,
            "recipient": decrypt_str(fernet, contact.email_enc),
            "subject": decrypt_str(fernet, draft.subject_enc),
            "body": decrypt_str(fernet, draft.body_enc),
            "claims": [c for c in claims if c],
            "decided": await db.scalar(select(Approval).where(Approval.draft_id == draft.id)),
        },
    )


@router.post("/ui/drafts/{draft_id}/decision")
async def draft_decision(
    request: Request,
    db: Db,
    draft_id: uuid.UUID,
    decision: Annotated[str, Form()],
    note: Annotated[str, Form()] = "",
) -> RedirectResponse:
    draft = await db.get(MessageDraft, draft_id)
    outreach = await db.get(Outreach, draft.outreach_id) if draft else None
    if draft is None or outreach is None:
        return _redirect("/ui/drafts")
    try:
        await approval_service.decide(
            db,
            draft=draft,
            outreach=outreach,
            decision=decision,
            decided_by=ACTOR,
            clock=request.app.state.clock,
            note=note or None,
        )
        if decision == "approved" and draft.stage in followup_service.IMPLEMENTED_STAGES:
            await followup_service.enqueue_approved_job(
                db,
                outreach_id=outreach.id,
                stage=draft.stage,
                draft_id=draft.id,
                run_at=request.app.state.clock.now(),
            )
    except ApprovalError:
        pass  # already decided / wrong state — idempotent no-op for the UI
    await db.commit()
    return _redirect("/ui/drafts")


@router.get("/ui/outreach/{outreach_id}", response_class=HTMLResponse)
async def outreach_audit(request: Request, db: Db, outreach_id: uuid.UUID) -> HTMLResponse:
    """The full correlation chain for one outreach (ARCH §21)."""
    outreach = await db.get(Outreach, outreach_id)
    events = (await db.execute(select(AuditEvent).order_by(AuditEvent.created_at))).scalars().all()
    chain = [
        e for e in events if str(outreach_id) in str(e.correlation) or e.entity_id == outreach_id
    ]
    attempts = (
        (await db.execute(select(SendAttempt).where(SendAttempt.outreach_id == outreach_id)))
        .scalars()
        .all()
    )
    return render(request, "outreach.html", {"o": outreach, "chain": chain, "attempts": attempts})

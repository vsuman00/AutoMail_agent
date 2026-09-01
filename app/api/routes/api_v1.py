"""JSON control-plane API (`/api/v1`) for the Next.js UI.

Mirrors the Jinja/HTMX surfaces 1:1 — same services, same policy gates, same
audit trail — but speaks JSON instead of HTML forms, so a Next.js frontend can
drive the platform. Both UIs coexist; the token middleware in main.py already
covers these routes (only /api/healthz is public).
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api import serializers as json
from app.api.routes.ui import ACTOR, Db, FernetDep, _fernet
from app.api.routes.ui_claims import HARD_GATED_TYPES, parse_resume_block
from app.core.crypto import decrypt_str, get_pepper
from app.core.uploads import UploadRejected, validate_upload
from app.db.models import (
    Approval,
    AuditEvent,
    Campaign,
    CampaignContact,
    CandidateClaim,
    CandidateProfile,
    Contact,
    DeadLetterItem,
    DeliveryEvent,
    DraftClaimReference,
    MessageDraft,
    Outreach,
    ResumeAsset,
    ResumeVersion,
    SafetyControl,
    SendAttempt,
    SuppressionEntry,
    UserAccount,
)
from app.domain import audit
from app.services import approval_service, followup_service, import_service, resume_service
from app.services.approval_service import ApprovalError

router = APIRouter(tags=["api-v1"])


class DraftDecisionBody(BaseModel):
    decision: str
    note: str = ""


class ClaimActionBody(BaseModel):
    action: str


class ClaimsImportBody(BaseModel):
    resume_block: str


class ContactIntakeBody(BaseModel):
    source: Literal["manual", "paste"]
    rows: list[dict[str, str]] = Field(min_length=1, max_length=5000)


def _import_summary(summary: import_service.ImportSummary) -> dict[str, Any]:
    return {
        "batch_id": str(summary.batch_id),
        "total": summary.total,
        "imported": summary.imported,
        "duplicates": summary.duplicates,
        "quarantined": summary.quarantined,
    }


@router.post("/resumes", status_code=201)
async def upload_resume(
    request: Request,
    db: Db,
    fernet: FernetDep,
    file: UploadFile,
    label: str = Form(""),
) -> dict[str, Any]:
    """Store one bounded, encrypted PDF version in quarantine/review state."""
    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")
    try:
        version = await resume_service.upload_resume(
            db,
            user_id=user_id,
            filename=file.filename or "resume.pdf",
            content=await file.read(),
            content_type=file.content_type,
            label=label,
            max_bytes=request.app.state.settings.max_upload_bytes,
            fernet=fernet,
        )
    except resume_service.ResumeError as exc:
        await db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    asset = await db.get(ResumeAsset, version.asset_id)
    return {
        "version_id": str(version.id),
        "asset_id": str(version.asset_id),
        "is_approved": version.is_approved,
        "scan_status": asset.scan_status if asset else None,
        "sha256": asset.sha256 if asset else None,
    }


@router.post("/resumes/{version_id}/approve")
async def approve_resume(db: Db, fernet: FernetDep, version_id: uuid.UUID) -> dict[str, bool | str]:
    version = await db.get(ResumeVersion, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="resume version not found")
    try:
        await resume_service.approve_resume(db, version=version, fernet=fernet)
    except resume_service.ResumeError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return {"version_id": str(version.id), "is_approved": version.is_approved}


@router.get("/dashboard")
async def dashboard_stats(db: Db) -> dict[str, int]:
    """Home-page counters — same aggregates as the Jinja dashboard."""

    async def count(model: Any) -> int:
        return int(await db.scalar(select(func.count()).select_from(model)) or 0)

    return {
        "contacts": await count(Contact),
        "campaigns": await count(Campaign),
        "drafts_pending": int(
            await db.scalar(
                select(func.count())
                .select_from(Outreach)
                .where(Outreach.state.in_(["READY_FOR_REVIEW", "FOLLOWUP_READY_FOR_REVIEW"]))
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


@router.post("/import")
async def import_upload(
    request: Request, db: Db, fernet: FernetDep, file: UploadFile
) -> dict[str, Any]:
    """CSV/XLSX contact import. Same validation + quarantine path as the HTML UI;
    the summary comes back as JSON instead of a rendered page."""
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
        raise HTTPException(
            status_code=400,
            detail={"reason": exc.reason, "detail": exc.detail},
        ) from exc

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
        raise HTTPException(
            status_code=400,
            detail={"reason": exc.reason, "detail": exc.detail},
        ) from exc
    await db.commit()
    return _import_summary(summary)


@router.post("/contacts/intake")
async def intake_contacts(request: Request, db: Db, body: ContactIntakeBody) -> dict[str, Any]:
    """Manual and paste-grid rows use the exact same importer as file uploads."""
    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")
    try:
        summary = await import_service.run_rows_import(
            db,
            user_id=user_id,
            rows=body.rows,
            source_type=body.source,
            source_reference=f"{body.source}:ui",
            clock=request.app.state.clock,
            fernet=_fernet(request),
            pepper=get_pepper(env=request.app.state.settings.env),
            max_rows=request.app.state.settings.max_import_rows,
        )
    except UploadRejected as exc:
        await db.rollback()
        raise HTTPException(
            status_code=400, detail={"reason": exc.reason, "detail": exc.detail}
        ) from exc
    await db.commit()
    return _import_summary(summary)


@router.get("/drafts")
async def review_queue(request: Request, db: Db) -> dict[str, Any]:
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
    return {
        "items": [
            {
                "draft": json.draft_json(draft),
                "outreach": json.outreach_json(outreach),
                "contact": json.contact_json(contact, decrypt_str(fernet, contact.email_enc)),
                "subject": decrypt_str(fernet, draft.subject_enc),
            }
            for draft, outreach, contact in rows
        ]
    }


@router.get("/drafts/{draft_id}")
async def draft_detail(request: Request, db: Db, draft_id: uuid.UUID) -> dict[str, Any]:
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
    decided = await db.scalar(select(Approval).where(Approval.draft_id == draft.id))
    return {
        "draft": json.draft_json(draft),
        "outreach": json.outreach_json(outreach),
        "contact": json.contact_json(contact, decrypt_str(fernet, contact.email_enc)),
        "subject": decrypt_str(fernet, draft.subject_enc),
        "body": decrypt_str(fernet, draft.body_enc),
        "claims": [json.claim_json(c) for c in claims if c is not None],
        "decided": json.approval_json(decided) if decided is not None else None,
    }


@router.post("/drafts/{draft_id}/decision")
async def draft_decision(
    request: Request, db: Db, draft_id: uuid.UUID, body: DraftDecisionBody
) -> dict[str, Any]:
    if body.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be approved|rejected")
    draft = await db.get(MessageDraft, draft_id)
    outreach = await db.get(Outreach, draft.outreach_id) if draft else None
    if draft is None or outreach is None:
        raise HTTPException(status_code=404, detail="draft not found")
    try:
        await approval_service.decide(
            db,
            draft=draft,
            outreach=outreach,
            decision=body.decision,
            decided_by=ACTOR,
            clock=request.app.state.clock,
            note=body.note or None,
        )
        if body.decision == "approved" and draft.stage in followup_service.IMPLEMENTED_STAGES:
            await followup_service.enqueue_approved_job(
                db,
                outreach_id=outreach.id,
                stage=draft.stage,
                draft_id=draft.id,
                run_at=request.app.state.clock.now(),
            )
    except ApprovalError as exc:
        # already decided / wrong state — the HTML UI treats this as a no-op; the
        # JSON API reports it so the frontend can refresh the queue.
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc) or "already_decided") from exc
    await db.commit()
    return {"ok": True}


class ProfileLinksBody(BaseModel):
    links: list[str] = []


@router.get("/claims")
async def list_claims(db: Db) -> dict[str, Any]:
    claims = (
        (await db.execute(select(CandidateClaim).order_by(CandidateClaim.created_at.desc())))
        .scalars()
        .all()
    )
    profile = await db.scalar(select(CandidateProfile).limit(1))
    return {
        "claims": [json.claim_json(c) for c in claims],
        "hard_gated_types": sorted(HARD_GATED_TYPES),
        "links_allowlist": list(profile.links_allowlist or []) if profile else [],
    }


@router.post("/claims/links")
async def update_profile_links(db: Db, body: ProfileLinksBody) -> dict[str, Any]:
    """Save allowed resume/portfolio/LinkedIn URLs for anti-hallucination QA checks."""
    profile = await db.scalar(select(CandidateProfile).limit(1))
    if profile is None:
        user = await db.scalar(select(UserAccount).limit(1))
        if user is None:
            raise HTTPException(status_code=400, detail="no user — run scripts/clean_data.py first")
        profile = CandidateProfile(user_id=user.id, full_name=user.display_name, headline="")
        db.add(profile)
        await db.flush()
    clean_links = [link.strip() for link in body.links if link.strip()]
    profile.links_allowlist = clean_links
    await db.commit()
    return {"ok": True, "links_allowlist": clean_links}


@router.post("/claims/import")
async def import_claims(db: Db, body: ClaimsImportBody) -> dict[str, Any]:
    """Deterministic resume-block parse (no LLM). Claims land unverified — the
    owner confirms each one before drafting agents may use it."""
    profile = await db.scalar(select(CandidateProfile).limit(1))
    if profile is None:
        user = await db.scalar(select(UserAccount).limit(1))
        if user is None:
            raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")
        profile = CandidateProfile(user_id=user.id, full_name=user.display_name, headline="")
        db.add(profile)
        await db.flush()
    parsed = parse_resume_block(body.resume_block)
    for text, kind in parsed:
        db.add(
            CandidateClaim(
                profile_id=profile.id,
                claim_text=text,
                claim_type=kind,
                hard_gated=kind in HARD_GATED_TYPES,
                source="resume_import",
                verified_by_user=False,
                status="active",
            )
        )
    await audit.record(
        db,
        actor=ACTOR,
        action="claims.imported",
        entity_type="candidate_claim",
        entity_id=profile.id,
        detail={"count": len(parsed), "source": "resume_import", "via": "api_v1"},
    )
    await db.commit()
    return {"imported": len(parsed)}


@router.post("/claims/{claim_id}/action")
async def claim_action(db: Db, claim_id: uuid.UUID, body: ClaimActionBody) -> dict[str, Any]:
    action = body.action
    if action not in ("verify", "retire", "dispute", "reactivate"):
        raise HTTPException(status_code=400, detail="unknown action")
    claim = await db.get(CandidateClaim, claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail="claim not found")
    if action == "verify":
        claim.verified_by_user = True
        claim.status = "active"
    elif action == "retire":
        claim.status = "retired"
    elif action == "dispute":
        claim.status = "disputed"
    else:  # reactivate
        claim.status = "active"
    await audit.record(
        db,
        actor=ACTOR,
        action=f"claim.{action}d",
        entity_type="candidate_claim",
        entity_id=claim.id,
        detail={"claim_type": claim.claim_type},
    )
    await db.commit()
    return {"ok": True, "claim": json.claim_json(claim)}


@router.get("/outreach/{outreach_id}")
async def outreach_audit(db: Db, outreach_id: uuid.UUID) -> dict[str, Any]:
    """The full correlation chain for one outreach (ARCH §21)."""
    outreach = await db.get(Outreach, outreach_id)
    if outreach is None:
        raise HTTPException(status_code=404, detail="outreach not found")
    events = (await db.execute(select(AuditEvent).order_by(AuditEvent.created_at))).scalars().all()
    chain = [
        e for e in events if str(outreach_id) in str(e.correlation) or e.entity_id == outreach_id
    ]
    attempts = (
        (await db.execute(select(SendAttempt).where(SendAttempt.outreach_id == outreach_id)))
        .scalars()
        .all()
    )
    delivery_events = (
        (
            await db.execute(
                select(DeliveryEvent)
                .where(DeliveryEvent.outreach_id == outreach_id)
                .order_by(DeliveryEvent.occurred_at, DeliveryEvent.id)
            )
        )
        .scalars()
        .all()
    )
    return {
        "outreach": json.outreach_json(outreach),
        "chain": [json.audit_event_json(e) for e in chain],
        "attempts": [json.send_attempt_json(a) for a in attempts],
        "delivery_events": [json.delivery_event_json(event) for event in delivery_events],
    }

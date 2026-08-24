"""Campaign lifecycle JSON API (`/api/v1/campaigns*`) — same service calls and
state machine as the Jinja UI (ARCH §11.1), with JSON bodies and responses."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api import serializers as json
from app.api.routes.api_v1_operations import operation_json
from app.api.routes.ui import ACTOR, Db, _fernet
from app.core.crypto import decrypt_str
from app.db.models import (
    Campaign,
    CampaignBatch,
    CampaignBatchContact,
    CampaignContact,
    Contact,
    MessageTemplate,
    Operation,
    Outreach,
    SendingIdentity,
    TemplateVersion,
)
from app.domain import safety
from app.providers.base import provider_capabilities_for_kind
from app.services import campaign_preparation_service, campaign_service, operation_service, tenancy
from app.services.campaign_service import CampaignError

router = APIRouter(tags=["api-v1-campaigns"])

CAMPAIGN_ACTIONS = ("validate", "approve", "start", "enqueue", "halt", "resume")


class CampaignCreateBody(BaseModel):
    name: str
    template_version_id: uuid.UUID
    sending_identity_id: uuid.UUID
    contact_ids: list[uuid.UUID] = Field(min_length=1)


class CampaignBatchCreateBody(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1)
    attachment_mode: str = "none"
    resume_version_id: uuid.UUID | None = None
    daily_cap: int | None = None
    selection_note: str = ""


class CampaignActionBody(BaseModel):
    action: str
    batch_id: uuid.UUID | None = None


@router.get("/campaigns")
async def list_campaigns(request: Request, db: Db) -> dict[str, Any]:
    campaigns = (
        (await db.execute(select(Campaign).order_by(Campaign.created_at.desc()))).scalars().all()
    )
    templates = (
        await db.execute(
            select(TemplateVersion, MessageTemplate.name)
            .join(MessageTemplate, TemplateVersion.template_id == MessageTemplate.id)
            .where(TemplateVersion.active.is_(True), TemplateVersion.lint_status == "passed")
        )
    ).all()
    identities = (await db.execute(select(SendingIdentity))).scalars().all()
    fernet = _fernet(request)
    contacts = (await db.execute(select(Contact).order_by(Contact.display_name))).scalars().all()
    return {
        "campaigns": [json.campaign_json(c) for c in campaigns],
        "templates": [json.template_version_json(tv, name) for tv, name in templates],
        "identities": [json.identity_json(i, decrypt_str(fernet, i.email_enc)) for i in identities],
        "contacts": [json.contact_json(c, decrypt_str(fernet, c.email_enc)) for c in contacts],
        "contact_count": len(contacts),
    }


@router.post("/campaigns", status_code=201)
async def create_campaign(db: Db, body: CampaignCreateBody) -> dict[str, Any]:
    try:
        campaign = await campaign_service.create_campaign(
            db,
            name=body.name,
            template_version_id=body.template_version_id,
            sending_identity_id=body.sending_identity_id,
            contact_ids=body.contact_ids,
            actor=ACTOR,
        )
    except CampaignError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return {"id": str(campaign.id)}


@router.post("/campaigns/{campaign_id}/batches", status_code=201)
async def create_batch(
    db: Db, campaign_id: uuid.UUID, body: CampaignBatchCreateBody
) -> dict[str, Any]:
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="campaign not found")
    try:
        batch = await campaign_service.create_batch(
            db,
            campaign=campaign,
            contact_ids=body.contact_ids,
            actor=ACTOR,
            attachment_mode=body.attachment_mode,
            resume_version_id=body.resume_version_id,
            daily_cap=body.daily_cap,
            selection_note=body.selection_note,
        )
    except CampaignError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    batch_contacts = await db.execute(
        select(CampaignBatchContact.contact_id).where(CampaignBatchContact.batch_id == batch.id)
    )
    return {
        "id": str(batch.id),
        "campaign_id": str(batch.campaign_id),
        "state": batch.state,
        "contact_ids": [str(row[0]) for row in batch_contacts],
    }


@router.get("/campaigns/{campaign_id}")
async def campaign_detail(request: Request, db: Db, campaign_id: uuid.UUID) -> dict[str, Any]:
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="campaign not found")
    members = (
        await db.execute(
            select(CampaignContact, Contact)
            .join(Contact, CampaignContact.contact_id == Contact.id)
            .where(CampaignContact.campaign_id == campaign_id)
        )
    ).all()
    outreaches = (
        (
            await db.execute(
                select(Outreach)
                .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
                .where(CampaignContact.campaign_id == campaign_id)
            )
        )
        .scalars()
        .all()
    )
    batches = (
        await db.scalars(
            select(CampaignBatch)
            .where(CampaignBatch.campaign_id == campaign_id)
            .order_by(CampaignBatch.batch_no.desc())
        )
    ).all()
    batch_rows: list[dict[str, Any]] = []
    for batch in batches:
        selected = await db.scalar(
            select(func.count(CampaignBatchContact.id)).where(
                CampaignBatchContact.batch_id == batch.id
            )
        )
        batch_rows.append(
            {
                "id": str(batch.id),
                "batch_no": batch.batch_no,
                "state": batch.state,
                "attachment_mode": batch.attachment_mode,
                "resume_version_id": str(batch.resume_version_id)
                if batch.resume_version_id
                else None,
                "selected_count": int(selected or 0),
                "created_at": batch.created_at.isoformat() if batch.created_at else None,
            }
        )
    operations = (
        await db.scalars(
            select(Operation)
            .where(
                Operation.op_type == "campaign.prepare",
                Operation.target_type == "campaign_batch",
                Operation.target_id.in_([batch.id for batch in batches]),
            )
            .order_by(Operation.created_at.desc())
        )
    ).all()
    fernet = _fernet(request)
    return {
        "campaign": json.campaign_json(campaign),
        "members": [
            json.campaign_member_json(m, c, decrypt_str(fernet, c.email_enc)) for m, c in members
        ],
        "outreaches": [json.outreach_json(o) for o in outreaches],
        "batches": batch_rows,
        "operations": [operation_json(op) for op in operations],
    }


@router.post("/campaigns/{campaign_id}/action")
async def campaign_action(
    request: Request, db: Db, campaign_id: uuid.UUID, body: CampaignActionBody
) -> dict[str, Any]:
    """validate → approve → start (drafts) → enqueue, plus halt/resume. Every
    transition goes through campaign_service — the JSON API adds no shortcuts."""
    action = body.action
    if action not in CAMPAIGN_ACTIONS:
        raise HTTPException(status_code=400, detail=f"action must be one of {CAMPAIGN_ACTIONS}")
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="campaign not found")
    identity = await db.get(SendingIdentity, campaign.sending_identity_id)
    if identity is None:
        raise HTTPException(status_code=409, detail="identity_missing")
    clock = request.app.state.clock
    try:
        batch = None
        if action in ("start", "enqueue"):
            if body.batch_id is None:
                raise CampaignError("explicit_batch_required")
            batch = await db.get(CampaignBatch, body.batch_id)
            if batch is None:
                raise CampaignError("campaign_batch_missing")
        if action == "validate":
            await campaign_service.run_eligibility(db, campaign=campaign, actor=ACTOR, clock=clock)
        elif action == "approve":
            await campaign_service.approve_campaign(
                db,
                campaign=campaign,
                identity=identity,
                actor=ACTOR,
                clock=clock,
                provider_capabilities=provider_capabilities_for_kind(
                    request.app.state.settings.provider_kind
                ),
            )
        elif action == "start":
            assert batch is not None
            context = await tenancy.resolve_community_context(db)
            idempotency_key = f"campaign.prepare:{campaign.id}:{batch.id}"
            operation = await operation_service.find_by_idempotency_key(
                db, context, idempotency_key
            )
            if operation is None:
                outreaches = await campaign_service.start_campaign(
                    db,
                    campaign=campaign,
                    identity=identity,
                    batch=batch,
                    actor=ACTOR,
                )
                detail = {
                    "campaign_id": str(campaign.id),
                    "batch_id": str(batch.id),
                    "selected_count": int((batch.policy_snapshot or {}).get("selected_count", 0)),
                }
                operation, created = await operation_service.create_operation(
                    db,
                    context,
                    op_type=campaign_preparation_service.PREPARATION_OPERATION_TYPE,
                    idempotency_key=idempotency_key,
                    target_type="campaign_batch",
                    target_id=batch.id,
                    progress_total=len(outreaches),
                    actor=ACTOR,
                    detail=detail,
                    clock=clock,
                )
                if created:
                    await campaign_preparation_service.enqueue_batch_jobs(
                        db,
                        campaign=campaign,
                        batch=batch,
                        operation=operation,
                        outreach_ids=[outreach.id for outreach in outreaches],
                        clock=clock,
                    )
        elif action == "enqueue":
            assert batch is not None
            await campaign_service.enqueue_approved(
                db, campaign=campaign, batch=batch, actor=ACTOR, clock=clock
            )
        elif action == "halt":
            await safety.set_halt(
                db,
                scope="campaign",
                scope_id=campaign.id,
                reason="manual campaign halt",
                set_by=ACTOR,
            )
        else:  # resume
            await safety.clear_halt(db, scope="campaign", scope_id=campaign.id, cleared_by=ACTOR)
    except CampaignError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    response: dict[str, Any] = {"ok": True, "state": campaign.state}
    if action == "start":
        assert operation is not None
        response["operation"] = operation_json(operation)
    return response

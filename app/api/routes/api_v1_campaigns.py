"""Campaign lifecycle JSON API (`/api/v1/campaigns*`) — same service calls and
state machine as the Jinja UI (ARCH §11.1), with JSON bodies and responses."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.api import serializers as json
from app.api.routes.ui import ACTOR, Db, _fernet
from app.api.routes.ui_campaigns import _generate_drafts
from app.core.crypto import decrypt_str
from app.db.models import (
    Campaign,
    CampaignContact,
    Contact,
    MessageTemplate,
    Outreach,
    SendingIdentity,
    TemplateVersion,
)
from app.domain import safety
from app.services import campaign_service
from app.services.campaign_service import CampaignError

router = APIRouter(tags=["api-v1-campaigns"])

CAMPAIGN_ACTIONS = ("validate", "approve", "start", "enqueue", "halt", "resume")


class CampaignCreateBody(BaseModel):
    name: str
    template_version_id: uuid.UUID
    sending_identity_id: uuid.UUID


class CampaignActionBody(BaseModel):
    action: str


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
    contact_count = len((await db.execute(select(Contact.id))).scalars().all())
    return {
        "campaigns": [json.campaign_json(c) for c in campaigns],
        "templates": [json.template_version_json(tv, name) for tv, name in templates],
        "identities": [json.identity_json(i, decrypt_str(fernet, i.email_enc)) for i in identities],
        "contact_count": contact_count,
    }


@router.post("/campaigns", status_code=201)
async def create_campaign(db: Db, body: CampaignCreateBody) -> dict[str, Any]:
    contact_ids = (await db.execute(select(Contact.id))).scalars().all()
    try:
        campaign = await campaign_service.create_campaign(
            db,
            name=body.name,
            template_version_id=body.template_version_id,
            sending_identity_id=body.sending_identity_id,
            contact_ids=list(contact_ids),
            actor=ACTOR,
        )
    except CampaignError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return {"id": str(campaign.id)}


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
    fernet = _fernet(request)
    return {
        "campaign": json.campaign_json(campaign),
        "members": [
            json.campaign_member_json(m, c, decrypt_str(fernet, c.email_enc)) for m, c in members
        ],
        "outreaches": [json.outreach_json(o) for o in outreaches],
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
        if action == "validate":
            await campaign_service.run_eligibility(db, campaign=campaign, actor=ACTOR, clock=clock)
        elif action == "approve":
            await campaign_service.approve_campaign(
                db, campaign=campaign, identity=identity, actor=ACTOR, clock=clock
            )
        elif action == "start":
            outreaches = await campaign_service.start_campaign(
                db, campaign=campaign, identity=identity, actor=ACTOR
            )
            await _generate_drafts(db, request, campaign, outreaches)
        elif action == "enqueue":
            await campaign_service.enqueue_approved(db, campaign=campaign, actor=ACTOR, clock=clock)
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
    return {"ok": True, "state": campaign.state}

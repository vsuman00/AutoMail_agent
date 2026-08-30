"""Campaign lifecycle UI actions (ARCH §11.1). All POSTs redirect (303)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.ui import ACTOR, Db, render
from app.db.models import (
    Campaign,
    CampaignBatch,
    CampaignContact,
    Contact,
    MessageTemplate,
    Outreach,
    SendingIdentity,
    TemplateVersion,
)
from app.providers.base import provider_capabilities_for_kind
from app.services import campaign_service, drafting_service
from app.services.campaign_service import CampaignError

router = APIRouter(tags=["ui-campaigns"])


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


@router.get("/ui/campaigns", response_class=HTMLResponse)
async def list_campaigns(request: Request, db: Db) -> HTMLResponse:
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
    identities = (
        (await db.execute(select(SendingIdentity).where(SendingIdentity.health == "healthy")))
        .scalars()
        .all()
    )
    contacts = (await db.execute(select(Contact).order_by(Contact.display_name))).scalars().all()
    return render(
        request,
        "campaigns.html",
        {
            "campaigns": campaigns,
            "templates": templates,
            "identities": identities,
            "contacts": contacts,
            "contact_count": len(contacts),
        },
    )


@router.post("/ui/campaigns")
async def create_campaign(
    request: Request,
    db: Db,
    name: Annotated[str, Form()],
    template_version_id: Annotated[str, Form()],
    sending_identity_id: Annotated[str, Form()],
    contact_ids: Annotated[list[str] | None, Form()] = None,
) -> RedirectResponse:
    if not contact_ids:
        return _redirect("/ui/campaigns?error=explicit_contact_selection_required")
    try:
        selected_contact_ids = [uuid.UUID(contact_id) for contact_id in contact_ids]
    except ValueError:
        return _redirect("/ui/campaigns?error=invalid_contact_id")
    campaign = await campaign_service.create_campaign(
        db,
        name=name,
        template_version_id=uuid.UUID(template_version_id),
        sending_identity_id=uuid.UUID(sending_identity_id),
        contact_ids=selected_contact_ids,
        actor=ACTOR,
    )
    await db.commit()
    return _redirect(f"/ui/campaigns/{campaign.id}")


@router.get("/ui/campaigns/{campaign_id}", response_class=HTMLResponse)
async def campaign_detail(request: Request, db: Db, campaign_id: uuid.UUID) -> HTMLResponse:
    campaign = await db.get(Campaign, campaign_id)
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
    error = request.query_params.get("error")
    return render(
        request,
        "campaign_detail.html",
        {"c": campaign, "members": members, "outreaches": outreaches, "error": error},
    )


@router.post("/ui/campaigns/{campaign_id}/action")
async def campaign_action(
    request: Request,
    db: Db,
    campaign_id: uuid.UUID,
    action: Annotated[str, Form()],
    batch_id: Annotated[str | None, Form()] = None,
) -> RedirectResponse:
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None:
        return _redirect("/ui/campaigns")
    identity = await db.get(SendingIdentity, campaign.sending_identity_id)
    if identity is None:
        return _redirect(f"/ui/campaigns/{campaign_id}?error=identity_missing")
    clock = request.app.state.clock
    try:
        batch = None
        if action in ("start", "enqueue"):
            if not batch_id:
                raise CampaignError("explicit_batch_required")
            try:
                batch = await db.get(CampaignBatch, uuid.UUID(batch_id))
            except ValueError as exc:
                raise CampaignError("invalid_batch_id") from exc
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
            outreaches = await campaign_service.start_campaign(
                db, campaign=campaign, identity=identity, batch=batch, actor=ACTOR
            )
            await _generate_drafts(db, request, campaign, outreaches)
        elif action == "enqueue":
            assert batch is not None
            await campaign_service.enqueue_approved(
                db, campaign=campaign, batch=batch, actor=ACTOR, clock=clock
            )
        elif action == "halt":
            from app.domain import safety

            await safety.set_halt(
                db,
                scope="campaign",
                scope_id=campaign.id,
                reason="manual campaign halt",
                set_by=ACTOR,
            )
        elif action == "resume":
            from app.domain import safety

            await safety.clear_halt(db, scope="campaign", scope_id=campaign.id, cleared_by=ACTOR)
        else:
            raise CampaignError(f"unknown_action:{action}")
    except CampaignError as exc:
        await db.rollback()
        return _redirect(f"/ui/campaigns/{campaign_id}?error={exc}")
    await db.commit()
    return _redirect(f"/ui/campaigns/{campaign_id}")


async def _generate_drafts(
    db: AsyncSession, request: Request, campaign: Campaign, outreaches: list[Outreach]
) -> None:
    from app.agents.gateway import Gateway, ProviderNotConfigured, provider_for
    from app.api.routes.ui import _fernet
    from app.db.models import CandidateClaim, CandidateProfile, Company

    settings = request.app.state.settings
    fernet = _fernet(request)
    profile = await db.scalar(select(CandidateProfile).limit(1))
    tv = await db.get(TemplateVersion, campaign.template_version_id)
    identity = await db.get(SendingIdentity, campaign.sending_identity_id)
    if profile is None or tv is None or identity is None:
        raise CampaignError("missing_profile_template_or_identity — run scripts/seed_dev.py")
    claims = list(
        (
            await db.execute(
                select(CandidateClaim).where(
                    CandidateClaim.verified_by_user.is_(True), CandidateClaim.status == "active"
                )
            )
        )
        .scalars()
        .all()
    )
    # Optional LLM drafting (ADR-018): only when enabled AND a provider is wired.
    # A missing key / misconfigured provider silently falls back to deterministic.
    gateway = None
    if settings.llm_mode != "off":
        try:
            gateway = Gateway(
                provider=provider_for(settings), settings=settings, clock=request.app.state.clock
            )
        except ProviderNotConfigured:
            gateway = None  # no key wired — deterministic drafting continues
    for outreach in outreaches:
        member = await db.get(CampaignContact, outreach.campaign_contact_id)
        contact = await db.get(Contact, member.contact_id) if member else None
        if contact is None:
            raise CampaignError("member_contact_missing")
        company = await db.get(Company, contact.company_id) if contact.company_id else None
        await drafting_service.generate_draft(
            db,
            outreach=outreach,
            campaign=campaign,
            contact=contact,
            company_name=company.name if company else "",
            identity=identity,
            profile=profile,
            claims=claims,
            template_version=tv,
            fernet=fernet,
            clock=request.app.state.clock,
            actor=ACTOR,
            settings=settings,
            gateway=gateway,
        )

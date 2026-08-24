"""Drafting (ARCH §9.4; ADR-004/009): deterministic core + optional LLM agent.

Deterministic path: builds drafts from a linted template + verified claims only.
The claim sentence is rendered FROM the claim registry (not free text), so
`draft_claim_reference` rows are truthful by construction.

Agent path (Phase 4, only when a gateway is supplied and `llm_mode != 'off'`):
the model composes the template-variable layout; claim text and the compliance
footer are rendered by the system, never by the model. Every agent output runs
through the deterministic QA rules before it can become a draft — a rejection
rolls the attempt out via savepoint (no partial provenance persists) and falls
back to the deterministic draft. The system never invents.
"""

import uuid

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import drafting as drafting_agent
from app.agents.gateway import Gateway, LlmGatewayError
from app.agents.qa import check_draft_rules
from app.core.clock import Clock
from app.core.config import Settings
from app.core.crypto import decrypt_str, encrypt_str
from app.db.models import (
    Campaign,
    CampaignBatch,
    CampaignBatchContact,
    CandidateClaim,
    CandidateProfile,
    Contact,
    DraftClaimReference,
    Job,
    MessageDraft,
    Outreach,
    ResumeAsset,
    ResumeVersion,
    SendingIdentity,
    TemplateVersion,
)
from app.domain import audit
from app.domain.hashing import content_hash
from app.domain.states import OutreachState
from app.domain.templates import OPT_OUT_LINE, render_template

MAX_DRAFTS_PER_OUTREACH = 3  # regeneration cap (ARCH §11.2)


def _first_name(display_name: str) -> str:
    parts = display_name.strip().split()
    return parts[0] if parts else "there"


def build_values(
    *,
    contact: Contact,
    company_name: str,
    identity: SendingIdentity,
    profile: CandidateProfile,
    claim: CandidateClaim | None,
    sender_address: str,
) -> dict[str, str]:
    """The closed template-variable context shared by both drafting paths."""
    return {
        "recipient_first_name": _first_name(contact.display_name),
        "recipient_name": contact.display_name or "there",
        "company_name": company_name or "your team",
        "role_title": contact.job_title or "the role",
        "sender_name": identity.display_name,
        "sender_headline": profile.headline,
        "claim_sentence": claim.claim_text if claim else "",
        "sender_address": sender_address,
        "opt_out_line": OPT_OUT_LINE,
    }


def deterministic_warnings(
    *, claim: CandidateClaim | None, company_name: str, contact: Contact
) -> list[str]:
    warnings: list[str] = []
    if claim is None:
        warnings.append("no_verified_claims")
    if not company_name:
        warnings.append("generic_company")
    if not contact.display_name:
        warnings.append("generic_recipient")
    return warnings


async def generate_draft(
    session: AsyncSession,
    *,
    outreach: Outreach,
    campaign: Campaign,
    contact: Contact,
    company_name: str,
    identity: SendingIdentity,
    profile: CandidateProfile,
    claims: list[CandidateClaim],  # pre-filtered: active + verified_by_user
    template_version: TemplateVersion,
    fernet: Fernet,
    clock: Clock,
    actor: str,
    settings: Settings | None = None,
    gateway: Gateway | None = None,
    job_text: str = "",
) -> MessageDraft:
    """Draft one outreach. Agent drafting is attempted first when enabled and
    available; ANY agent failure falls back to the deterministic template draft
    (ARCH §9.4) — the caller's contract is unchanged: a draft always exists."""
    if outreach.state not in (OutreachState.DRAFTING, OutreachState.REJECTED):
        raise RuntimeError(f"cannot draft from outreach state {outreach.state}")

    sender = decrypt_str(fernet, identity.email_enc)
    recipient = decrypt_str(fernet, contact.email_enc)
    address = decrypt_str(fernet, identity.physical_postal_address_enc or "")
    attachment_mode, resume_version_id, attachment_sha256 = await _attachment_binding(
        session, outreach=outreach, profile=profile
    )

    if settings is not None and gateway is not None and settings.llm_mode != "off":
        agent_draft = await _try_agent_draft(
            session,
            outreach=outreach,
            campaign=campaign,
            contact=contact,
            company_name=company_name,
            identity=identity,
            profile=profile,
            claims=claims,
            template_version=template_version,
            sender_address=address,
            fernet=fernet,
            gateway=gateway,
            job_text=job_text,
            clock=clock,
            attachment_mode=attachment_mode,
            resume_version_id=resume_version_id,
            attachment_sha256=attachment_sha256,
        )
        if agent_draft is not None:
            return agent_draft

    claim = claims[0] if claims else None
    warnings = deterministic_warnings(claim=claim, company_name=company_name, contact=contact)
    values = build_values(
        contact=contact,
        company_name=company_name,
        identity=identity,
        profile=profile,
        claim=claim,
        sender_address=address,
    )
    subject = render_template(template_version.subject_tpl, values)
    body = render_template(template_version.body_tpl, values)
    return await _persist(
        session,
        outreach=outreach,
        campaign=campaign,
        contact=contact,
        profile=profile,
        fernet=fernet,
        subject=subject,
        body=body,
        sender=sender,
        recipient=recipient,
        origin="deterministic",
        agent_run_id=None,
        claim_refs=[(claim, "claim_sentence")] if claim is not None else [],
        qa_status="warned" if warnings else "passed",
        warnings=warnings,
        actor=actor,
        clock=clock,
        attachment_mode=attachment_mode,
        resume_version_id=resume_version_id,
        attachment_sha256=attachment_sha256,
    )


async def _attachment_binding(
    session: AsyncSession, *, outreach: Outreach, profile: CandidateProfile
) -> tuple[str, uuid.UUID | None, str | None]:
    """Resolve the sealed batch's exact reviewed PDF, if this batch uses one."""
    batch = await session.scalar(
        select(CampaignBatch)
        .join(CampaignBatchContact, CampaignBatchContact.batch_id == CampaignBatch.id)
        .where(
            CampaignBatchContact.campaign_contact_id == outreach.campaign_contact_id,
            CampaignBatch.state == "sealed",
        )
    )
    if batch is None:
        resume_id = profile.default_resume_version_id
        if resume_id is None:
            return "none", None, None
        version = await session.get(ResumeVersion, resume_id)
        asset = await session.get(ResumeAsset, version.asset_id) if version else None
        if (
            version is None
            or asset is None
            or not version.is_approved
            or asset.scan_status != "clean"
            or not asset.blob_enc
        ):
            raise RuntimeError("attachment_not_reviewable")
        return "attachment", version.id, asset.sha256
    if batch.attachment_mode != "attachment":
        return "none", None, None
    version = await session.get(ResumeVersion, batch.resume_version_id)
    asset = await session.get(ResumeAsset, version.asset_id) if version else None
    if (
        version is None
        or asset is None
        or not version.is_approved
        or asset.scan_status != "clean"
        or not asset.blob_enc
    ):
        raise RuntimeError("attachment_not_reviewable")
    return "attachment", version.id, asset.sha256


async def _try_agent_draft(
    session: AsyncSession,
    *,
    outreach: Outreach,
    campaign: Campaign,
    contact: Contact,
    company_name: str,
    identity: SendingIdentity,
    profile: CandidateProfile,
    claims: list[CandidateClaim],
    template_version: TemplateVersion,
    sender_address: str,
    fernet: Fernet,
    gateway: Gateway,
    job_text: str,
    clock: Clock,
    attachment_mode: str,
    resume_version_id: uuid.UUID | None,
    attachment_sha256: str | None,
) -> MessageDraft | None:
    """Agent attempt inside a savepoint; returns None on any failure so the
    caller falls back. `agent_run` holds only schema-validated, QA-gated
    provenance — a rejected attempt is rolled out entirely."""
    ctx = drafting_agent.DraftContext(
        profile=profile,
        claims=claims,
        contact=contact,
        company_name=company_name,
        identity_name=identity.display_name,
        template_version=template_version,
        sender_address=sender_address,
    )
    paid = gateway.provider.name in ("openai", "anthropic")
    savepoint = await session.begin_nested()
    try:
        result = await drafting_agent.run_agent_draft(
            session, gateway, ctx, paid=paid, job_text=job_text
        )
    except LlmGatewayError:
        await savepoint.rollback()
        return None

    output = result.output
    claim_by_id = {str(c.id): c for c in claims}
    values = build_values(
        contact=contact,
        company_name=company_name,
        identity=identity,
        profile=profile,
        claim=claim_by_id.get(output.claim_ids_used[0]) if output.claim_ids_used else None,
        sender_address=sender_address,
    )
    try:
        subject = render_template(output.subject, values)
        body = render_template(output.body, values)
    except (KeyError, ValueError):
        await savepoint.rollback()
        return None

    check = check_draft_rules(
        subject=subject,
        body=body,
        contact=contact,
        company_name=company_name,
        claims=claims,
        claims_used_ids=output.claim_ids_used,
        links_allowlist=list(profile.links_allowlist or []),
        sender_address=sender_address,
    )
    if not check.ok:
        await savepoint.rollback()
        return None

    await savepoint.commit()
    claim_refs = [
        (claim_by_id[cid], f"agent_claim:{cid}")
        for cid in output.claim_ids_used
        if cid in claim_by_id
    ]
    return await _persist(
        session,
        outreach=outreach,
        campaign=campaign,
        contact=contact,
        profile=profile,
        fernet=fernet,
        subject=subject,
        body=body,
        sender=decrypt_str(fernet, identity.email_enc),
        recipient=decrypt_str(fernet, contact.email_enc),
        origin="agent",
        agent_run_id=result.run.id,
        claim_refs=claim_refs,
        qa_status=check.status,
        warnings=list(output.warnings) + list(check.warnings),
        actor=f"agent:{result.run.id}",
        clock=clock,
        attachment_mode=attachment_mode,
        resume_version_id=resume_version_id,
        attachment_sha256=attachment_sha256,
    )


async def _persist(
    session: AsyncSession,
    *,
    outreach: Outreach,
    campaign: Campaign,
    contact: Contact,
    profile: CandidateProfile,
    fernet: Fernet,
    subject: str,
    body: str,
    sender: str,
    recipient: str,
    origin: str,
    agent_run_id: uuid.UUID | None,
    claim_refs: list[tuple[CandidateClaim, str]],
    qa_status: str,
    warnings: list[str],
    actor: str,
    clock: Clock,
    attachment_mode: str,
    resume_version_id: uuid.UUID | None,
    attachment_sha256: str | None,
) -> MessageDraft:
    attachments = (
        [f"{resume_version_id}:{attachment_sha256}"]
        if attachment_mode == "attachment" and resume_version_id and attachment_sha256
        else []
    )
    draft = MessageDraft(
        outreach_id=outreach.id,
        stage="initial",
        subject_enc=encrypt_str(fernet, subject),
        body_enc=encrypt_str(fernet, body),
        resume_version_id=resume_version_id,
        attachment_mode=attachment_mode,
        attachment_sha256=attachment_sha256,
        content_hash=content_hash(
            subject=subject,
            body=body,
            attachment_ids=attachments,
            sender=sender,
            recipient=recipient,
        ),
        origin=origin,
        agent_run_id=agent_run_id,
        qa_status=qa_status,
        warnings=warnings,
    )
    session.add(draft)
    await session.flush()
    for claim, span in claim_refs:
        session.add(DraftClaimReference(draft_id=draft.id, claim_id=claim.id, span_note=span))
    # Enqueue the deterministic QA re-check (idempotent). The handler re-reads the
    # draft from the DB, so a stale payload never matters (ADR-006).
    now = clock.now()
    await session.execute(
        pg_insert(Job)
        .values(
            queue="draft_qa",
            payload={"draft_id": str(draft.id), "campaign_id": str(campaign.id)},
            idempotency_key=f"job:draft_qa:{draft.id}",
            run_at=now,
            visible_at=now,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    outreach.state = OutreachState.READY_FOR_REVIEW
    await audit.record(
        session,
        actor=actor,
        action="draft.generated",
        entity_type="message_draft",
        entity_id=draft.id,
        correlation={"outreach_id": str(outreach.id), "campaign_id": str(campaign.id)},
        detail={
            "origin": origin,
            "warnings": warnings,
            "qa_status": qa_status,
            "content_hash": draft.content_hash,
        },
    )
    return draft

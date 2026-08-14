"""Deterministic drafting (ARCH §9.4; ADR-004/009).

Builds drafts from a linted template + verified claims only. The claim sentence
is rendered FROM the claim registry (not free text), so `draft_claim_reference`
rows are truthful by construction. LLM-based drafting arrives in Phase 4 behind
the same interface.
"""

from cryptography.fernet import Fernet
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import decrypt_str, encrypt_str
from app.db.models import (
    Campaign,
    CandidateClaim,
    CandidateProfile,
    Contact,
    DraftClaimReference,
    MessageDraft,
    Outreach,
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
) -> MessageDraft:
    if outreach.state not in (OutreachState.DRAFTING, OutreachState.REJECTED):
        raise RuntimeError(f"cannot draft from outreach state {outreach.state}")

    warnings: list[str] = []
    claim = claims[0] if claims else None
    if claim is None:
        warnings.append("no_verified_claims")
    if not company_name:
        warnings.append("generic_company")
    if not contact.display_name:
        warnings.append("generic_recipient")

    sender = decrypt_str(fernet, identity.email_enc)
    recipient = decrypt_str(fernet, contact.email_enc)
    address = decrypt_str(fernet, identity.physical_postal_address_enc or "")
    values = {
        "recipient_first_name": _first_name(contact.display_name),
        "recipient_name": contact.display_name or "there",
        "company_name": company_name or "your team",
        "role_title": contact.job_title or "the role",
        "sender_name": identity.display_name,
        "sender_headline": profile.headline,
        "claim_sentence": claim.claim_text if claim else "",
        "sender_address": address,
        "opt_out_line": OPT_OUT_LINE,
    }
    subject = render_template(template_version.subject_tpl, values)
    body = render_template(template_version.body_tpl, values)

    attachments = (
        [str(profile.default_resume_version_id)] if profile.default_resume_version_id else []
    )
    draft = MessageDraft(
        outreach_id=outreach.id,
        stage="initial",
        subject_enc=encrypt_str(fernet, subject),
        body_enc=encrypt_str(fernet, body),
        resume_version_id=profile.default_resume_version_id,
        content_hash=content_hash(
            subject=subject,
            body=body,
            attachment_ids=attachments,
            sender=sender,
            recipient=recipient,
        ),
        origin="deterministic",
        qa_status="warned" if warnings else "passed",
        warnings=warnings,
    )
    session.add(draft)
    await session.flush()
    if claim is not None:
        session.add(
            DraftClaimReference(draft_id=draft.id, claim_id=claim.id, span_note="claim_sentence")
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
            "origin": "deterministic",
            "warnings": warnings,
            "content_hash": draft.content_hash,
        },
    )
    return draft

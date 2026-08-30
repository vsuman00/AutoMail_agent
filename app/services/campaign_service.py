"""Campaign lifecycle (ARCH §11.1): create → validate → approve → start → enqueue."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    Campaign,
    CampaignBatch,
    CampaignBatchContact,
    CampaignContact,
    CampaignMembershipSnapshot,
    Contact,
    Job,
    JurisdictionPolicy,
    Outreach,
    PolicyDecision,
    ResumeAsset,
    ResumeVersion,
    SendingIdentity,
    SuppressionEntry,
    TemplateVersion,
)
from app.domain import audit, policy, safety
from app.domain.jurisdiction import resolve_policy_key
from app.domain.states import CampaignState, OutreachState
from app.providers.base import (
    ProviderCapabilities,
    require_pdf_attachment_capability,
)


class CampaignError(RuntimeError):
    pass


BATCH_ATTACHMENT_MODES = ("none", "attachment", "allowlisted_link")


async def create_batch(
    session: AsyncSession,
    *,
    campaign: Campaign,
    contact_ids: list[uuid.UUID],
    actor: str,
    attachment_mode: str = "none",
    resume_version_id: uuid.UUID | None = None,
    daily_cap: int | None = None,
    selection_note: str = "",
) -> CampaignBatch:
    """Create an explicit, sealed recipient batch (DATA_MODEL §3/§10.6).

    Invariants (Gate 3):
    - every selected contact must already be a member of the campaign —
      selection is never implicit and never expands to all contacts;
    - duplicates in ``contact_ids`` collapse to one membership row;
    - batch membership rows equal exactly the selected set.
    """
    from app.db.models import CampaignBatchContact

    if not contact_ids:
        raise CampaignError("batch requires an explicit non-empty contact selection")
    if attachment_mode not in BATCH_ATTACHMENT_MODES:
        raise CampaignError(f"attachment_mode must be one of {BATCH_ATTACHMENT_MODES}")
    if attachment_mode == "attachment" and resume_version_id is None:
        raise CampaignError("attachment mode requires a reviewed resume_version_id")
    if attachment_mode == "attachment":
        resume = await session.get(ResumeVersion, resume_version_id)
        asset = await session.get(ResumeAsset, resume.asset_id) if resume else None
        if (
            resume is None
            or asset is None
            or not resume.is_approved
            or asset.scan_status != "clean"
            or not asset.blob_enc
        ):
            raise CampaignError("attachment mode requires a reviewed resume_version_id")

    members = {
        row[0]
        for row in await session.execute(
            select(CampaignContact.contact_id).where(CampaignContact.campaign_id == campaign.id)
        )
    }
    unknown = set(contact_ids) - members
    if unknown:
        raise CampaignError(
            f"{len(unknown)} selected contact(s) are not campaign members; "
            "add them to the campaign explicitly instead"
        )

    batch_no = (
        await session.scalar(
            select(func.max(CampaignBatch.batch_no)).where(CampaignBatch.campaign_id == campaign.id)
        )
        or 0
    ) + 1

    batch = CampaignBatch(
        workspace_id=campaign.workspace_id,
        campaign_id=campaign.id,
        batch_no=batch_no,
        state="sealed",
        attachment_mode=attachment_mode,
        resume_version_id=resume_version_id,
        daily_cap=daily_cap,
        policy_snapshot={"selected_count": len(set(contact_ids))},
        selection_note=selection_note[:500],
        created_by=actor[:100],
    )
    session.add(batch)
    await session.flush()

    for cid in sorted(set(contact_ids)):
        cc_id = await session.scalar(
            select(CampaignContact.id).where(
                CampaignContact.campaign_id == campaign.id,
                CampaignContact.contact_id == cid,
            )
        )
        session.add(
            CampaignBatchContact(batch_id=batch.id, contact_id=cid, campaign_contact_id=cc_id)
        )

    await audit.record(
        session,
        actor=actor,
        action="campaign.batch_created",
        entity_type="campaign_batch",
        entity_id=batch.id,
        detail={
            "campaign_id": str(campaign.id),
            "batch_no": batch_no,
            "selected": len(set(contact_ids)),
            "attachment_mode": attachment_mode,
        },
    )
    return batch


async def create_campaign(
    session: AsyncSession,
    *,
    name: str,
    template_version_id: uuid.UUID,
    sending_identity_id: uuid.UUID,
    contact_ids: list[uuid.UUID],
    max_followups: int = 1,
    daily_cap: int = 5,
    dry_run: bool = False,
    actor: str,
) -> Campaign:
    if not contact_ids:
        raise CampaignError("campaign requires an explicit non-empty contact selection")
    identity = await session.get(SendingIdentity, sending_identity_id)
    if identity is None or identity.health != "healthy":
        raise CampaignError("sending_identity_not_ready")
    selected_contact_ids = sorted(set(contact_ids))
    campaign = Campaign(
        name=name,
        state=CampaignState.DRAFT,
        template_version_id=template_version_id,
        sending_identity_id=sending_identity_id,
        max_followups=min(max_followups, 2),  # D11 hard ceiling
        daily_cap=daily_cap,
        dry_run=dry_run,
    )
    session.add(campaign)
    await session.flush()
    for cid in selected_contact_ids:
        session.add(CampaignContact(campaign_id=campaign.id, contact_id=cid))
    await audit.record(
        session,
        actor=actor,
        action="campaign.created",
        entity_type="campaign",
        entity_id=campaign.id,
        detail={"members": len(selected_contact_ids)},
    )
    return campaign


async def run_eligibility(
    session: AsyncSession, *, campaign: Campaign, actor: str, clock: Clock
) -> dict[str, int]:
    """Evaluate every member; record a PolicyDecision per member (never a bool)."""
    if campaign.state not in (CampaignState.DRAFT, CampaignState.VALIDATING):
        raise CampaignError(f"cannot validate from state {campaign.state}")
    campaign.state = CampaignState.VALIDATING
    members = (
        (
            await session.execute(
                select(CampaignContact).where(CampaignContact.campaign_id == campaign.id)
            )
        )
        .scalars()
        .all()
    )
    policies = {
        p.region: p for p in (await session.execute(select(JurisdictionPolicy))).scalars().all()
    }
    counts = {"eligible": 0, "ineligible": 0, "suppressed": 0}
    for member in members:
        contact = await session.get(Contact, member.contact_id)
        assert contact is not None
        v = contact.validation or {}
        suppressed = await session.scalar(
            select(SuppressionEntry.id).where(
                SuppressionEntry.email_hash == contact.normalized_email_hash,
                SuppressionEntry.active.is_(True),
            )
        )
        key = resolve_policy_key(contact.region)
        row = policies.get(key) or policies.get("*")
        result = policy.evaluate(
            policy.EligibilityInput(
                email_syntax_ok=bool(v.get("syntax_ok")),
                mx_status=str(v.get("mx_status", "unknown")),
                is_disposable=bool(v.get("disposable")),
                has_provenance=bool(contact.source_reference),
                is_suppressed=suppressed is not None,
                jurisdiction_allowed=bool(row and row.allowed),
                basis_ok=bool(
                    row and row.required_basis and contact.outreach_basis in row.required_basis
                ),
            )
        )
        decision = PolicyDecision(
            entity_type="campaign_contact",
            entity_id=member.id,
            decision=result.decision,
            ruleset_version=result.ruleset_version,
            reasons=list(result.reasons) + [f"warn:{w}" for w in result.warnings],
            jurisdiction_ref=key,
        )
        session.add(decision)
        await session.flush()
        member.policy_decision_id = decision.id
        if suppressed is not None:
            member.eligibility = "suppressed"
            counts["suppressed"] += 1
        elif result.decision == "allow":
            member.eligibility = "eligible"
            counts["eligible"] += 1
        else:
            member.eligibility = "ineligible:" + ",".join(result.reasons)
            counts["ineligible"] += 1
        await audit.record(
            session,
            actor=actor,
            action="eligibility.decided",
            entity_type="campaign_contact",
            entity_id=member.id,
            correlation={"campaign_id": str(campaign.id)},
            detail={"decision": result.decision, "reasons": list(result.reasons)},
        )
    campaign.state = CampaignState.AWAITING_APPROVAL
    return counts


async def approve_campaign(
    session: AsyncSession,
    *,
    campaign: Campaign,
    identity: SendingIdentity,
    actor: str,
    clock: Clock,
    provider_capabilities: ProviderCapabilities | None = None,
) -> None:
    """Freeze policy + membership snapshots (ARCH §11.1 entry conditions)."""
    if campaign.state != CampaignState.AWAITING_APPROVAL:
        raise CampaignError(f"cannot approve from state {campaign.state}")
    tv = await session.get(TemplateVersion, campaign.template_version_id)
    if tv is None or tv.lint_status != "passed" or not tv.active:
        raise CampaignError("template_version_not_linted_or_inactive")
    if not identity.physical_postal_address_enc:
        raise CampaignError("sender_postal_address_missing")  # O2 — CAN-SPAM
    attachment_batch = await session.scalar(
        select(CampaignBatch).where(
            CampaignBatch.campaign_id == campaign.id,
            CampaignBatch.attachment_mode == "attachment",
        )
    )
    if attachment_batch is not None:
        capabilities = provider_capabilities or ProviderCapabilities(provider="unconfigured")
        try:
            require_pdf_attachment_capability(capabilities)
        except ValueError as exc:
            raise CampaignError(str(exc)) from exc
    policies = (await session.execute(select(JurisdictionPolicy))).scalars().all()
    campaign.policy_snapshot = {
        "ruleset_version": policy.RULESET_VERSION,
        "jurisdictions": [
            {"region": p.region, "allowed": p.allowed, "footer_profile": p.footer_profile}
            for p in policies
        ],
        "taken_at": clock.now().isoformat(),
    }
    members = (
        (
            await session.execute(
                select(CampaignContact).where(
                    CampaignContact.campaign_id == campaign.id,
                    CampaignContact.eligibility == "eligible",
                )
            )
        )
        .scalars()
        .all()
    )
    for member in members:
        session.add(
            CampaignMembershipSnapshot(
                campaign_id=campaign.id,
                contact_id=member.contact_id,
                snapshot={"eligibility": member.eligibility},
                taken_at=clock.now(),
            )
        )
    campaign.state = CampaignState.APPROVED
    campaign.approved_by = actor
    campaign.approved_at = clock.now()
    await audit.record(
        session,
        actor=actor,
        action="campaign.approved",
        entity_type="campaign",
        entity_id=campaign.id,
        detail={"eligible_members": len(members)},
    )


async def start_campaign(
    session: AsyncSession,
    *,
    campaign: Campaign,
    identity: SendingIdentity,
    batch: CampaignBatch,
    actor: str,
) -> list[Outreach]:
    """APPROVED → RUNNING for one sealed batch; creates selected outreaches."""
    if campaign.state != CampaignState.APPROVED:
        raise CampaignError(f"cannot start from state {campaign.state}")
    batch = await _locked_sealed_batch(session, campaign=campaign, batch=batch)
    halts = await safety.halted_scopes(session, identity_id=identity.id, campaign_id=campaign.id)
    if halts:
        raise CampaignError(f"safety_halt_active:{','.join(halts)}")
    if identity.health != "healthy":
        raise CampaignError(f"identity_not_healthy:{identity.health}")
    campaign.state = CampaignState.RUNNING
    members = (
        (
            await session.execute(
                select(CampaignContact)
                .join(
                    CampaignBatchContact,
                    CampaignBatchContact.campaign_contact_id == CampaignContact.id,
                )
                .where(
                    CampaignBatchContact.batch_id == batch.id,
                    CampaignContact.campaign_id == campaign.id,
                    CampaignContact.eligibility == "eligible",
                )
            )
        )
        .scalars()
        .all()
    )
    if not members:
        raise CampaignError("batch_has_no_eligible_recipients")
    campaign.state = CampaignState.RUNNING
    outreaches: list[Outreach] = []
    for member in members:
        outreach = Outreach(
            campaign_contact_id=member.id,
            state=OutreachState.DRAFTING,
            rfc_message_id=f"<{uuid.uuid4()}@automail.local>",
        )
        session.add(outreach)
        outreaches.append(outreach)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="campaign.started",
        entity_type="campaign",
        entity_id=campaign.id,
        correlation={"batch_id": str(batch.id)},
        detail={"batch_id": str(batch.id), "outreaches": len(outreaches)},
    )
    return outreaches


async def enqueue_approved(
    session: AsyncSession, *, campaign: Campaign, batch: CampaignBatch, actor: str, clock: Clock
) -> int:
    """Selected approved outreaches → SCHEDULED + send jobs for one sealed batch."""
    if campaign.state != CampaignState.RUNNING:
        raise CampaignError(f"cannot enqueue from state {campaign.state}")
    batch = await _locked_sealed_batch(session, campaign=campaign, batch=batch)
    rows = (
        (
            await session.execute(
                select(Outreach)
                .join(CampaignContact, Outreach.campaign_contact_id == CampaignContact.id)
                .join(
                    CampaignBatchContact,
                    CampaignBatchContact.campaign_contact_id == CampaignContact.id,
                )
                .where(
                    CampaignBatchContact.batch_id == batch.id,
                    CampaignContact.campaign_id == campaign.id,
                    Outreach.state == OutreachState.APPROVED,
                )
            )
        )
        .scalars()
        .all()
    )
    enqueued = 0
    for outreach in rows:
        outreach.state = OutreachState.SCHEDULED
        outreach.next_action_at = clock.now()
        result = await session.execute(
            pg_insert(Job)
            .values(
                queue="send",
                payload={"outreach_id": str(outreach.id), "batch_id": str(batch.id)},
                idempotency_key=f"job:send:{outreach.id}:initial",
                correlation_id=outreach.id,
                run_at=clock.now(),  # clock-injected, not server default (ARCH §13)
                visible_at=clock.now(),
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
        )
        enqueued += int(getattr(result, "rowcount", 0) or 0)
    await audit.record(
        session,
        actor=actor,
        action="campaign.enqueued",
        entity_type="campaign",
        entity_id=campaign.id,
        correlation={"batch_id": str(batch.id)},
        detail={"batch_id": str(batch.id), "new_jobs": enqueued, "matched": len(rows)},
    )
    return enqueued


async def _locked_sealed_batch(
    session: AsyncSession, *, campaign: Campaign, batch: CampaignBatch
) -> CampaignBatch:
    current = await session.scalar(
        select(CampaignBatch).where(CampaignBatch.id == batch.id).with_for_update()
    )
    if current is None:
        raise CampaignError("campaign_batch_missing")
    if current.campaign_id != campaign.id:
        raise CampaignError("campaign_batch_campaign_mismatch")
    if current.state != "sealed":
        raise CampaignError(f"campaign_batch_not_sealed:{current.state}")
    selected = await session.scalar(
        select(func.count(CampaignBatchContact.id)).where(
            CampaignBatchContact.batch_id == current.id
        )
    )
    if not selected:
        raise CampaignError("campaign_batch_empty")
    return current

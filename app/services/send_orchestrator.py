"""Send orchestration with the transactional pre-send gate (ADR-013).

Gate transaction: lock outreach FOR UPDATE → verify approval hash + expiry →
recompute draft hash (tamper check) → suppression → safety controls → campaign
RUNNING → identity health + postal address → consume rate tokens → insert
send_attempt (unique per outreach+stage) → state SENDING → outbox. Commit. Only
then call the provider. Any check failure rolls everything back.

ADR-007: a pre-existing attempt with result=NULL means a crash after the gate —
the outcome is unknown; we NEVER blind-resubmit.
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import decrypt_str, encrypt_str
from app.db.models import (
    Approval,
    Campaign,
    CampaignContact,
    CandidateClaim,
    CandidateProfile,
    Company,
    Contact,
    DeliveryEvent,
    Job,
    MessageDraft,
    OutboxEvent,
    Outreach,
    ProviderConnection,
    SendAttempt,
    SendingIdentity,
    SuppressionEntry,
    TemplateVersion,
)
from app.domain import audit, ratelimit, safety
from app.domain.hashing import content_hash
from app.domain.states import FollowupState, OutreachState, SendAttemptResult
from app.domain.templates import OPT_OUT_LINE, render_template
from app.providers.base import EmailProvider, ProviderAttachment, ProviderMessage
from app.services import followup_service
from app.services.resume_service import ResumeError, verify_reviewed_resume


class GateError(RuntimeError):
    """Permanent gate failure — dead-letter immediately, never auto-retry."""


class FollowupApprovalRequired(RuntimeError):
    """The follow-up draft was materialized and must be reviewed before sending."""


class UnknownOutcomeError(RuntimeError):
    """ADR-007: crash after gate — requires reconciliation, never blind retry."""


class LeaseLostError(RuntimeError):
    """The worker lost its job lease before an external provider side effect."""


class RateLimitExceeded(RuntimeError):
    """Transient — requeue after `retry_after` (provider Retry-After) or at the
    next sending window when unset."""

    def __init__(self, message: str, retry_after: timedelta | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


async def _assert_connected_sender(session: AsyncSession, *, sender: str, enforce: bool) -> None:
    if not enforce:
        return
    gmail = await session.scalar(
        select(ProviderConnection).where(ProviderConnection.provider == "gmail")
    )
    if (
        gmail is None
        or gmail.status != "valid"
        or not gmail.account_email
        or sender.casefold() != gmail.account_email.casefold()
    ):
        raise GateError("sender_not_connected_gmail_account")


async def _schedule_reconciliation(
    session: AsyncSession,
    *,
    outreach: Outreach,
    attempt: SendAttempt,
    now: datetime,
    error_class: str,
) -> None:
    """Persist one unknown provider outcome and its idempotent lookup job."""
    attempt.result = SendAttemptResult.TIMEOUT_UNKNOWN
    attempt.error_class = error_class
    outreach.state = OutreachState.PROVIDER_OUTCOME_UNKNOWN
    await session.execute(
        pg_insert(Job)
        .values(
            queue="reconcile",
            payload={"outreach_id": str(outreach.id), "attempt_id": str(attempt.id)},
            idempotency_key=f"job:reconcile:{outreach.id}:{attempt.id}",
            correlation_id=outreach.id,
            run_at=now + timedelta(minutes=5),
            visible_at=now + timedelta(minutes=5),
            max_attempts=4,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )


async def execute_send(
    session: AsyncSession,
    *,
    outreach_id: uuid.UUID,
    provider: EmailProvider,
    fernet: Fernet,
    clock: Clock,
    recipient_allowlist: frozenset[str] | None = None,
    enforce_connected_sender: bool = False,
    lease_check: Callable[[], Awaitable[None]] | None = None,
) -> SendAttempt:
    """`recipient_allowlist` is set in staging (D23): recipients outside it are
    hard-blocked at the gate. None in prod (jurisdiction policy governs there)."""
    outreach = await session.scalar(
        select(Outreach).where(Outreach.id == outreach_id).with_for_update()
    )
    if outreach is None:
        raise GateError("outreach_missing")
    if outreach.state == OutreachState.PROVIDER_ACCEPTED:
        existing = await session.scalar(
            select(SendAttempt).where(
                SendAttempt.outreach_id == outreach.id, SendAttempt.stage == "initial"
            )
        )
        assert existing is not None
        return existing  # idempotent replay — no second provider call
    if outreach.state == OutreachState.PROVIDER_OUTCOME_UNKNOWN:
        raise UnknownOutcomeError("reconciliation required before any retry")

    member = await session.get(CampaignContact, outreach.campaign_contact_id)
    campaign = await session.get(Campaign, member.campaign_id) if member else None
    contact = await session.get(Contact, member.contact_id) if member else None
    identity = (
        await session.get(SendingIdentity, campaign.sending_identity_id) if campaign else None
    )
    if member is None or campaign is None or contact is None or identity is None:
        raise GateError("broken_reference_chain")

    existing = await session.scalar(
        select(SendAttempt).where(
            SendAttempt.outreach_id == outreach.id, SendAttempt.stage == "initial"
        )
    )
    if existing is not None and existing.result is None:
        outreach.state = OutreachState.PROVIDER_OUTCOME_UNKNOWN
        await session.commit()
        raise UnknownOutcomeError(f"attempt {existing.id} has no recorded result")
    if outreach.state != OutreachState.SCHEDULED:
        raise GateError(f"bad_state:{outreach.state}")

    draft = await session.scalar(
        select(MessageDraft)
        .where(MessageDraft.outreach_id == outreach.id, MessageDraft.stage == "initial")
        .order_by(MessageDraft.created_at.desc())
        .limit(1)
    )
    approval = (
        await session.scalar(select(Approval).where(Approval.draft_id == draft.id))
        if draft
        else None
    )
    now = clock.now()
    if draft is None or approval is None or approval.decision != "approved":
        raise GateError("no_approved_draft")
    if approval.expires_at <= now:
        raise GateError("approval_expired")

    subject = decrypt_str(fernet, draft.subject_enc)
    body = decrypt_str(fernet, draft.body_enc)
    sender = decrypt_str(fernet, identity.email_enc)
    recipient = decrypt_str(fernet, contact.email_enc)
    attachment_ids: list[str] = []
    attachment: ProviderAttachment | None = None
    if draft.attachment_mode == "attachment":
        if draft.resume_version_id is None or draft.attachment_sha256 is None:
            raise GateError("attachment_binding_missing")
        try:
            _, asset, content = await verify_reviewed_resume(
                session, version_id=draft.resume_version_id, fernet=fernet
            )
        except ResumeError as exc:
            raise GateError("attachment_not_reviewable") from exc
        if asset.sha256 != draft.attachment_sha256:
            raise GateError("attachment_hash_mismatch")
        capabilities = getattr(provider, "capabilities", None)
        if capabilities is None or not capabilities.supports_pdf_attachments:
            raise GateError("provider_pdf_attachment_unsupported")
        attachment_ids = [f"{draft.resume_version_id}:{asset.sha256}"]
        attachment = ProviderAttachment(
            filename=f"resume-{draft.resume_version_id}.pdf",
            content_type="application/pdf",
            content=content,
            sha256=asset.sha256,
        )
    elif draft.resume_version_id is not None or draft.attachment_sha256 is not None:
        raise GateError("attachment_binding_mismatch")
    recomputed = content_hash(
        subject=subject,
        body=body,
        attachment_ids=attachment_ids,
        sender=sender,
        recipient=recipient,
    )
    if recomputed != approval.content_hash or draft.content_hash != approval.content_hash:
        raise GateError("content_hash_mismatch")  # tampered after approval
    if draft.qa_status.startswith("rejected"):
        raise GateError("draft_qa_rejected")

    if recipient_allowlist is not None and recipient not in recipient_allowlist:
        raise GateError("recipient_not_in_staging_allowlist")  # D23
    suppressed = await session.scalar(
        select(SuppressionEntry.id).where(
            SuppressionEntry.email_hash == contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    if suppressed is not None:
        raise GateError("suppressed")
    halts = await safety.halted_scopes(session, identity_id=identity.id, campaign_id=campaign.id)
    if halts:
        raise GateError(f"safety_halt:{','.join(halts)}")
    if campaign.state != "RUNNING":
        raise GateError(f"campaign_not_running:{campaign.state}")
    if identity.health != "healthy":
        raise GateError(f"identity_not_healthy:{identity.health}")
    await _assert_connected_sender(session, sender=sender, enforce=enforce_connected_sender)
    if not identity.physical_postal_address_enc:
        raise GateError("sender_postal_address_missing")

    buckets = ratelimit.bucket_keys(
        identity_id=identity.id,
        identity_capacity=ratelimit.identity_daily_capacity(
            first_send_at=identity.first_send_at,
            override=identity.daily_cap_override,
            now=now,
        ),
        campaign_id=campaign.id,
        campaign_cap=campaign.daily_cap,
        domain=recipient.rsplit("@", 1)[-1],
        day=now.date(),
    )
    ok, remaining = await ratelimit.consume_tokens(session, buckets)
    if not ok:
        raise RateLimitExceeded("daily cap reached — requeue next window")
    gate_checks = [
        "approval_valid",
        "hash_match",
        "not_suppressed",
        "controls_clear",
        "campaign_running",
        "identity_healthy",
        "address_set",
        "rate_ok",
    ]
    if enforce_connected_sender:
        gate_checks.insert(6, "sender_matches_connected_account")
    attempt = SendAttempt(
        outreach_id=outreach.id,
        stage="initial",
        idempotency_key=f"initial:{outreach.id}",
        gate_snapshot={
            "checks": gate_checks,
            "bucket_remaining": remaining,
            "at": now.isoformat(),
        },
    )
    session.add(attempt)
    outreach.state = OutreachState.SENDING
    session.add(
        OutboxEvent(
            kind="send.authorized",
            payload={"outreach_id": str(outreach.id), "attempt_id": str(attempt.id)},
            occurred_at=now,
        )
    )
    await session.commit()  # gate committed — provider call happens outside the tx

    if lease_check is not None:
        try:
            await lease_check()
        except LeaseLostError:
            outreach.state = OutreachState.SCHEDULED
            await session.delete(attempt)
            await session.commit()
            raise

    try:
        result = await provider.submit(
            ProviderMessage(
                to=recipient,
                from_address=sender,
                from_name=identity.display_name,
                subject=subject,
                body=body,
                rfc_message_id=outreach.rfc_message_id,
                list_unsubscribe_mailto=sender,
                attachment=attachment,
            ),
            idempotency_key=attempt.idempotency_key,
        )
    except Exception as exc:
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class="provider_exception",
        )
        await audit.record(
            session,
            actor="system:worker:send",
            action="send.timeout_unknown",
            entity_type="outreach",
            entity_id=outreach.id,
            correlation={"campaign_id": str(campaign.id)},
            detail={"attempt_id": str(attempt.id), "error_class": "provider_exception"},
        )
        await session.commit()
        raise UnknownOutcomeError("provider_outcome_unknown") from exc

    if result.kind == "retryable":
        # Provider asked us to back off (429/5xx) — revert to SCHEDULED so the
        # worker's requeue path handles it; the attempt stays result-NULL by design.
        outreach.state = OutreachState.SCHEDULED
        await session.delete(attempt)
        await session.commit()
        raise RateLimitExceeded(
            f"provider retryable: {result.error_class}",
            retry_after=timedelta(seconds=result.retry_after_seconds)
            if result.retry_after_seconds
            else None,
        )

    if result.kind not in ("accepted", "rejected", "timeout"):
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class="provider_unknown_result",
        )
        await audit.record(
            session,
            actor="system:worker:send",
            action="send.timeout_unknown",
            entity_type="outreach",
            entity_id=outreach.id,
            correlation={"campaign_id": str(campaign.id)},
            detail={"attempt_id": str(attempt.id), "error_class": "provider_unknown_result"},
        )
        await session.commit()
        return attempt

    attempt.result = {
        "accepted": SendAttemptResult.ACCEPTED,
        "rejected": SendAttemptResult.REJECTED,
        "timeout": SendAttemptResult.TIMEOUT_UNKNOWN,
    }[result.kind]
    attempt.error_class = result.error_class
    attempt.provider_request_id = result.provider_request_id
    if result.kind == "accepted":
        outreach.state = OutreachState.PROVIDER_ACCEPTED
        outreach.provider_message_id = result.provider_request_id
        outreach.thread_id = result.thread_id
        if identity.first_send_at is None:
            identity.first_send_at = now  # warm-up ramp anchor (D15)
        # ARCH §11.3: plan the conditional follow-up inside the same transaction
        await followup_service.schedule_followup(
            session, outreach=outreach, campaign=campaign, contact=contact, clock=clock
        )
        session.add(
            DeliveryEvent(
                outreach_id=outreach.id,
                kind="accepted",
                provider=provider.name,
                external_key=result.provider_request_id or attempt.idempotency_key,
            )
        )
    elif result.kind == "rejected":
        outreach.state = OutreachState.PROVIDER_REJECTED
        if result.error_class in ("auth", "permission"):
            # ARCH §14 tripwire: auth failure auto-stops the identity (criterion 10)
            identity.health = "auth_failed" if result.error_class == "auth" else "halted"
            await safety.set_halt(
                session,
                scope="identity",
                scope_id=identity.id,
                reason=f"provider_{result.error_class}_failure",
                set_by="system:tripwire",
            )
    else:
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class=result.error_class or "provider_timeout",
        )
    await audit.record(
        session,
        actor="system:worker:send",
        action=f"send.{attempt.result}",
        entity_type="outreach",
        entity_id=outreach.id,
        correlation={"campaign_id": str(campaign.id)},
        detail={"attempt_id": str(attempt.id), "error_class": result.error_class},
    )
    await session.commit()
    return attempt


def _first_name(display_name: str) -> str:
    """Mirror of drafting_service._first_name (kept private there)."""
    parts = display_name.strip().split()
    return parts[0] if parts else "there"


async def execute_followup_send(
    session: AsyncSession,
    *,
    outreach_id: uuid.UUID,
    provider: EmailProvider,
    fernet: Fernet,
    clock: Clock,
    recipient_allowlist: frozenset[str] | None = None,
    enforce_connected_sender: bool = False,
    lease_check: Callable[[], Awaitable[None]] | None = None,
) -> SendAttempt:
    """Follow-up gate (ARCH §11.3) with a distinct review/approval boundary.

    The first due-job execution materializes the immutable follow-up draft and
    returns for human review. Only a matching, unexpired approval can cross the
    provider side-effect boundary. Race safety still requires the outreach to be
    accepting follow-ups and the schedule to remain active.
    """
    outreach = await session.scalar(
        select(Outreach).where(Outreach.id == outreach_id).with_for_update()
    )
    if outreach is None:
        raise GateError("outreach_missing")
    replay = await session.scalar(
        select(SendAttempt).where(
            SendAttempt.outreach_id == outreach.id,
            SendAttempt.stage == "followup_1",
            SendAttempt.result == SendAttemptResult.ACCEPTED,
        )
    )
    if replay is not None:
        return replay  # idempotent replay — no second provider call

    followup = await followup_service.active_followup(session, outreach.id)
    if followup is None:
        raise GateError("no_due_followup")
    if outreach.state not in (
        OutreachState.PROVIDER_ACCEPTED,
        OutreachState.FOLLOWUP_READY_FOR_REVIEW,
        OutreachState.FOLLOWUP_APPROVED,
    ):
        # Lost the race with the inbound worker (reply/bounce/unsubscribe).
        await followup_service.cancel_all(
            session, outreach.id, FollowupState.CANCELLED_REPLY, "system:worker:followup"
        )
        await session.commit()
        raise GateError("outreach_not_accepting_followup")

    member = await session.get(CampaignContact, outreach.campaign_contact_id)
    campaign = await session.get(Campaign, member.campaign_id) if member else None
    contact = await session.get(Contact, member.contact_id) if member else None
    identity = (
        await session.get(SendingIdentity, campaign.sending_identity_id) if campaign else None
    )
    if member is None or campaign is None or contact is None or identity is None:
        raise GateError("broken_reference_chain")

    followup_template = (
        await session.get(TemplateVersion, campaign.followup_template_version_id)
        if campaign.followup_template_version_id
        else None
    )
    if (
        followup_template is None
        or followup_template.lint_status != "passed"
        or not followup_template.active
    ):
        raise GateError("followup_template_not_authorized")

    now = clock.now()
    sender = decrypt_str(fernet, identity.email_enc)
    recipient = decrypt_str(fernet, contact.email_enc)
    if recipient_allowlist is not None and recipient not in recipient_allowlist:
        raise GateError("recipient_not_in_staging_allowlist")  # D23
    suppressed = await session.scalar(
        select(SuppressionEntry.id).where(
            SuppressionEntry.email_hash == contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    if suppressed is not None:
        raise GateError("suppressed")
    halts = await safety.halted_scopes(session, identity_id=identity.id, campaign_id=campaign.id)
    if halts:
        raise GateError(f"safety_halt:{','.join(halts)}")
    if campaign.state != "RUNNING":
        raise GateError(f"campaign_not_running:{campaign.state}")
    if identity.health != "healthy":
        raise GateError(f"identity_not_healthy:{identity.health}")
    await _assert_connected_sender(session, sender=sender, enforce=enforce_connected_sender)
    if not identity.physical_postal_address_enc:
        raise GateError("sender_postal_address_missing")
    if outreach.followup_count >= campaign.max_followups:
        await followup_service.cancel_all(
            session, outreach.id, FollowupState.CANCELLED_POLICY, "system:worker:followup"
        )
        await session.commit()
        raise GateError("followup_limit_reached")

    draft = await session.scalar(
        select(MessageDraft)
        .where(MessageDraft.outreach_id == outreach.id, MessageDraft.stage == followup.stage)
        .order_by(MessageDraft.created_at.desc())
        .limit(1)
    )
    approval = (
        await session.scalar(select(Approval).where(Approval.draft_id == draft.id))
        if draft is not None
        else None
    )

    if draft is None:
        # Same rendering context as drafting_service.generate_draft. This first
        # pass deliberately does not consume a rate token or create an attempt.
        profile = await session.scalar(
            select(CandidateProfile).where(CandidateProfile.user_id == identity.user_id)
        )
        claim = (
            await session.scalar(
                select(CandidateClaim)
                .where(
                    CandidateClaim.profile_id == profile.id,
                    CandidateClaim.status == "active",
                    CandidateClaim.verified_by_user.is_(True),
                )
                .order_by(CandidateClaim.created_at)
                .limit(1)
            )
            if profile is not None
            else None
        )
        company = await session.get(Company, contact.company_id) if contact.company_id else None
        values = {
            "recipient_first_name": _first_name(contact.display_name),
            "recipient_name": contact.display_name or "there",
            "company_name": company.name if company else "your team",
            "role_title": contact.job_title or "the role",
            "sender_name": identity.display_name,
            "sender_headline": profile.headline if profile else "",
            "claim_sentence": claim.claim_text if claim else "",
            "sender_address": decrypt_str(fernet, identity.physical_postal_address_enc or ""),
            "opt_out_line": OPT_OUT_LINE,
        }
        subject = render_template(followup_template.subject_tpl, values)
        body = render_template(followup_template.body_tpl, values)
        draft = MessageDraft(
            outreach_id=outreach.id,
            stage=followup.stage,
            subject_enc=encrypt_str(fernet, subject),
            body_enc=encrypt_str(fernet, body),
            content_hash=content_hash(
                subject=subject,
                body=body,
                attachment_ids=[],
                sender=sender,
                recipient=recipient,
            ),
            origin="deterministic",
            qa_status="passed",
            warnings=[],
        )
        session.add(draft)
        outreach.state = OutreachState.FOLLOWUP_READY_FOR_REVIEW
        await session.flush()
        await audit.record(
            session,
            actor="system:worker:followup",
            action="followup.draft_ready_for_review",
            entity_type="message_draft",
            entity_id=draft.id,
            correlation={"outreach_id": str(outreach.id)},
            detail={"stage": followup.stage, "content_hash": draft.content_hash},
        )
        await session.commit()
        raise FollowupApprovalRequired("followup_approval_required")

    if approval is None or approval.decision != "approved":
        if approval is not None and approval.decision == "rejected":
            raise GateError("followup_draft_rejected")
        raise FollowupApprovalRequired("followup_approval_required")
    if outreach.state != OutreachState.FOLLOWUP_APPROVED:
        raise FollowupApprovalRequired("followup_approval_required")
    if approval.expires_at <= now:
        raise GateError("approval_expired")

    subject = decrypt_str(fernet, draft.subject_enc)
    body = decrypt_str(fernet, draft.body_enc)
    recomputed = content_hash(
        subject=subject,
        body=body,
        attachment_ids=[],
        sender=sender,
        recipient=recipient,
    )
    if recomputed != approval.content_hash or draft.content_hash != approval.content_hash:
        raise GateError("content_hash_mismatch")
    if draft.qa_status.startswith("rejected"):
        raise GateError("draft_qa_rejected")

    buckets = ratelimit.bucket_keys(
        identity_id=identity.id,
        identity_capacity=ratelimit.identity_daily_capacity(
            first_send_at=identity.first_send_at,
            override=identity.daily_cap_override,
            now=now,
        ),
        campaign_id=campaign.id,
        campaign_cap=campaign.daily_cap,
        domain=recipient.rsplit("@", 1)[-1],
        day=now.date(),
    )
    ok, remaining = await ratelimit.consume_tokens(session, buckets)
    if not ok:
        raise RateLimitExceeded("daily cap reached — requeue next window")
    gate_checks = [
        "followup_approval_valid",
        "followup_hash_match",
        "not_suppressed",
        "controls_clear",
        "campaign_running",
        "identity_healthy",
        "address_set",
        "followup_limit_ok",
        "rate_ok",
    ]
    if enforce_connected_sender:
        gate_checks.insert(6, "sender_matches_connected_account")
    attempt = SendAttempt(
        outreach_id=outreach.id,
        stage="followup_1",
        idempotency_key=f"followup_1:{outreach.id}",
        gate_snapshot={
            "checks": gate_checks,
            "bucket_remaining": remaining,
            "at": now.isoformat(),
        },
    )
    session.add(attempt)
    outreach.state = OutreachState.SENDING
    await session.flush()  # materialize attempt.id for the outbox payload
    session.add(
        OutboxEvent(
            kind="followup.authorized",
            payload={"outreach_id": str(outreach.id), "attempt_id": str(attempt.id)},
            occurred_at=now,
        )
    )
    await session.commit()  # gate committed — provider call happens outside the tx

    if lease_check is not None:
        try:
            await lease_check()
        except LeaseLostError:
            outreach.state = OutreachState.PROVIDER_ACCEPTED
            followup.state = FollowupState.DUE
            followup.claimed_by = None
            followup.lease_expires_at = None
            await session.delete(attempt)
            await session.commit()
            raise

    try:
        result = await provider.submit(
            ProviderMessage(
                to=recipient,
                from_address=sender,
                from_name=identity.display_name,
                subject=subject,
                body=body,
                rfc_message_id=outreach.rfc_message_id,
                list_unsubscribe_mailto=sender,
                in_reply_to=outreach.rfc_message_id,
                references=(outreach.rfc_message_id,),
                thread_id=outreach.thread_id,
            ),
            idempotency_key=attempt.idempotency_key,
        )
    except Exception as exc:
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class="provider_exception",
        )
        await audit.record(
            session,
            actor="system:worker:followup",
            action="followup.timeout_unknown",
            entity_type="outreach",
            entity_id=outreach.id,
            correlation={"campaign_id": str(campaign.id)},
            detail={"attempt_id": str(attempt.id), "error_class": "provider_exception"},
        )
        await session.commit()
        raise UnknownOutcomeError("provider_outcome_unknown") from exc

    if result.kind == "retryable":
        # Provider asked us to back off (429/5xx) — revert to PROVIDER_ACCEPTED so
        # the gate still recognizes the outreach as follow-up-eligible on retry
        # (reverting to SCHEDULED would read as a lost race and cancel the plan).
        # The attempt is deleted so a fresh idempotent attempt is created next run.
        outreach.state = OutreachState.PROVIDER_ACCEPTED
        await session.delete(attempt)
        await session.commit()
        raise RateLimitExceeded(
            f"provider retryable: {result.error_class}",
            retry_after=timedelta(seconds=result.retry_after_seconds)
            if result.retry_after_seconds
            else None,
        )

    if result.kind not in ("accepted", "rejected", "timeout"):
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class="provider_unknown_result",
        )
        await audit.record(
            session,
            actor="system:worker:followup",
            action="followup.timeout_unknown",
            entity_type="outreach",
            entity_id=outreach.id,
            correlation={"campaign_id": str(campaign.id)},
            detail={"attempt_id": str(attempt.id), "error_class": "provider_unknown_result"},
        )
        await session.commit()
        return attempt

    attempt.result = {
        "accepted": SendAttemptResult.ACCEPTED,
        "rejected": SendAttemptResult.REJECTED,
        "timeout": SendAttemptResult.TIMEOUT_UNKNOWN,
    }[result.kind]
    attempt.error_class = result.error_class
    attempt.provider_request_id = result.provider_request_id
    if result.kind == "accepted":
        outreach.state = OutreachState.PROVIDER_ACCEPTED
        outreach.followup_count += 1
        followup.state = FollowupState.SENT
        session.add(
            DeliveryEvent(
                outreach_id=outreach.id,
                kind="followup_accepted",
                provider=provider.name,
                external_key=result.provider_request_id or attempt.idempotency_key,
            )
        )
    elif result.kind == "rejected":
        outreach.state = OutreachState.PROVIDER_REJECTED
        if result.error_class in ("auth", "permission"):
            # ARCH §14 tripwire: auth failure auto-stops the identity (criterion 10)
            identity.health = "auth_failed" if result.error_class == "auth" else "halted"
            await safety.set_halt(
                session,
                scope="identity",
                scope_id=identity.id,
                reason=f"provider_{result.error_class}_failure",
                set_by="system:tripwire",
            )
    else:
        await _schedule_reconciliation(
            session,
            outreach=outreach,
            attempt=attempt,
            now=now,
            error_class=result.error_class or "provider_timeout",
        )
    await audit.record(
        session,
        actor="system:worker:followup",
        action=f"followup.{attempt.result}",
        entity_type="outreach",
        entity_id=outreach.id,
        correlation={"campaign_id": str(campaign.id)},
        detail={"attempt_id": str(attempt.id), "error_class": result.error_class},
    )
    await session.commit()
    return attempt

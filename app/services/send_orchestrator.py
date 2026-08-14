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
from datetime import timedelta

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import decrypt_str
from app.db.models import (
    Approval,
    Campaign,
    CampaignContact,
    Contact,
    DeliveryEvent,
    Job,
    MessageDraft,
    OutboxEvent,
    Outreach,
    SendAttempt,
    SendingIdentity,
    SuppressionEntry,
)
from app.domain import audit, ratelimit, safety
from app.domain.hashing import content_hash
from app.domain.states import OutreachState, SendAttemptResult
from app.providers.base import EmailProvider, ProviderMessage


class GateError(RuntimeError):
    """Permanent gate failure — dead-letter immediately, never auto-retry."""


class UnknownOutcomeError(RuntimeError):
    """ADR-007: crash after gate — requires reconciliation, never blind retry."""


class RateLimitExceeded(RuntimeError):
    """Transient — requeue after `retry_after` (provider Retry-After) or at the
    next sending window when unset."""

    def __init__(self, message: str, retry_after: timedelta | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


async def execute_send(
    session: AsyncSession,
    *,
    outreach_id: uuid.UUID,
    provider: EmailProvider,
    fernet: Fernet,
    clock: Clock,
    recipient_allowlist: frozenset[str] | None = None,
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
    recomputed = content_hash(
        subject=subject,
        body=body,
        attachment_ids=[str(draft.resume_version_id)] if draft.resume_version_id else [],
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
    attempt = SendAttempt(
        outreach_id=outreach.id,
        stage="initial",
        idempotency_key=f"initial:{outreach.id}",
        gate_snapshot={
            "checks": [
                "approval_valid",
                "hash_match",
                "not_suppressed",
                "controls_clear",
                "campaign_running",
                "identity_healthy",
                "address_set",
                "rate_ok",
            ],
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

    result = await provider.submit(
        ProviderMessage(
            to=recipient,
            from_address=sender,
            from_name=identity.display_name,
            subject=subject,
            body=body,
            rfc_message_id=outreach.rfc_message_id,
            list_unsubscribe_mailto=sender,
        ),
        idempotency_key=attempt.idempotency_key,
    )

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
        outreach.state = OutreachState.PROVIDER_OUTCOME_UNKNOWN
        # ADR-007: schedule reconciliation — the ONLY way this resolves.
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

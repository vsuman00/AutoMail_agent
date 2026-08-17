"""Inbound polling: replies, DSN bounces, unsubscribe keywords (ARCH §12 step 9;
ADR-011). Privacy rule: messages that don't match any outreach are NEVER stored
— the owner's personal inbox stays untouched. Every terminal outcome
(reply/unsubscribe/hard bounce) cancels pending follow-ups (ARCH §11.3).

Reply matching implements the full ARCH §15 precedence:
1. header match (high confidence) 2. provider threadId (high) 3. subject+domain
heuristic (low). Low confidence ⇒ paused_review — never auto-classified, never
auto-continued (D19). OOO pauses the follow-up instead of cancelling it (D18).
"""

import uuid
from typing import Literal

from cryptography.fernet import Fernet
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import decrypt_str, email_hash
from app.db.models import (
    CampaignContact,
    Contact,
    ConversationThread,
    DeliveryEvent,
    InboundMessage,
    InboxEvent,
    MessageDraft,
    Outreach,
    ProviderConnection,
    SuppressionEntry,
)
from app.domain import audit, reply_classifier, reply_matching
from app.domain.reply_matching import normalize_subject, sender_domain
from app.domain.states import FollowupState, OutreachState
from app.providers.base import InboundMessage as InboundMsg
from app.providers.base import InboundProvider
from app.providers.errors import CursorExpiredError
from app.services import followup_service

MatchConfidence = Literal["high", "low", "ambiguous"]

REPLIABLE_STATES = {
    OutreachState.PROVIDER_ACCEPTED,
    OutreachState.DELIVERY_PENDING,
    OutreachState.ASSUMED_DELIVERED,
    OutreachState.SCHEDULED,
    OutreachState.SENDING,
}


async def _header_match(session: AsyncSession, msg: InboundMsg) -> Outreach | None:
    """§15 item 1: In-Reply-To/References contain a known rfc_message_id."""
    candidates = {*msg.references} | ({msg.in_reply_to} if msg.in_reply_to else set())
    candidates = {c.strip() for c in candidates if c}
    if not candidates:
        return None
    hit: Outreach | None = await session.scalar(
        select(Outreach).where(Outreach.rfc_message_id.in_(candidates))
    )
    return hit


async def _thread_match(session: AsyncSession, msg: InboundMsg) -> Outreach | None:
    """§15 item 2: provider threadId equals outreach.thread_id."""
    if not msg.thread_id:
        return None
    hit: Outreach | None = await session.scalar(
        select(Outreach).where(Outreach.thread_id == msg.thread_id)
    )
    return hit


async def _heuristic_match(
    session: AsyncSession, msg: InboundMsg, fernet: Fernet
) -> tuple[Outreach | None, MatchConfidence]:
    """§15 item 3: normalized subject (Re: stripped) equals a sent subject AND
    sender domain equals the recipient domain (recruiter alias case). Exactly one
    candidate ⇒ low-confidence match; several ⇒ ambiguous; zero but subject alone
    matches a sent subject ⇒ ambiguous (worth human attention, never auto-act)."""
    norm = normalize_subject(msg.subject)
    dom = sender_domain(msg.from_address)
    if not norm or not dom:
        return None, "low"

    subject_hits: dict[uuid.UUID, tuple[Outreach, bool]] = {}  # outreach id → (outreach, dom ok)
    drafts = (
        (await session.execute(select(MessageDraft).where(MessageDraft.stage == "initial")))
        .scalars()
        .all()
    )
    for draft in drafts:
        if normalize_subject(decrypt_str(fernet, draft.subject_enc)) != norm:
            continue
        outreach = await session.get(Outreach, draft.outreach_id)
        if outreach is None:
            continue
        member = await session.get(CampaignContact, outreach.campaign_contact_id)
        contact = await session.get(Contact, member.contact_id) if member else None
        recipient_domain = (
            decrypt_str(fernet, contact.email_enc).rsplit("@", 1)[-1].casefold() if contact else ""
        )
        existing = subject_hits.get(outreach.id)
        domain_ok = recipient_domain == dom
        if existing is None or domain_ok:
            subject_hits[outreach.id] = (outreach, domain_ok)

    domain_hits = [o for o, ok in subject_hits.values() if ok]
    if len(domain_hits) == 1:
        return domain_hits[0], "low"
    if subject_hits:
        return None, "ambiguous"  # multiple candidates or domain mismatch — review
    return None, "low"


async def _ensure_thread(
    session: AsyncSession,
    msg: InboundMsg,
    *,
    outreach_id: uuid.UUID | None,
    state: str,
) -> ConversationThread:
    thread_key = msg.thread_id or f"msg:{msg.provider_message_id}"
    thread = await session.scalar(
        select(ConversationThread).where(ConversationThread.provider_thread_id == thread_key)
    )
    if thread is None:
        thread = ConversationThread(
            provider_thread_id=thread_key, outreach_id=outreach_id, state=state
        )
        session.add(thread)
        await session.flush()
        return thread
    if thread.outreach_id is None and outreach_id is not None:
        thread.outreach_id = outreach_id
    if state == "paused_review":
        thread.state = "paused_review"  # escalation is sticky until resolved
    return thread


async def _record_event(
    session: AsyncSession, provider_name: str, msg: InboundMsg, kind: str
) -> bool:
    """Dedup by (provider, external_id). Returns True when newly inserted."""
    result = await session.execute(
        pg_insert(InboxEvent)
        .values(provider=provider_name, external_id=msg.provider_message_id, kind=kind)
        .on_conflict_do_nothing(index_elements=["provider", "external_id"])
        .returning(InboxEvent.id)
    )
    return result.scalar_one_or_none() is not None


async def _suppress(session: AsyncSession, *, contact_hash: str, reason: str, source: str) -> None:
    await session.execute(
        pg_insert(SuppressionEntry)
        .values(
            email_hash=contact_hash,
            scope="email",
            reason=reason,
            source=source,
            created_by="system:inbound",
        )
        .on_conflict_do_nothing(index_elements=["email_hash"], index_where=text("active"))
    )


async def _store(
    session: AsyncSession,
    msg: InboundMsg,
    *,
    outreach_id: uuid.UUID | None,
    classification: str,
    pepper: bytes,
    confidence: float | None = None,
    rationale: str | None = None,
    thread_db_id: uuid.UUID | None = None,
) -> None:
    addr = reply_matching.sender_address(msg.from_address)
    session.add(
        InboundMessage(
            provider_message_id=msg.provider_message_id,
            thread_id=msg.thread_id,
            outreach_id=outreach_id,
            conversation_thread_id=thread_db_id,
            in_reply_to=msg.in_reply_to,
            from_hash=email_hash(pepper, addr) if addr else "unknown",
            classification=classification,
            classification_confidence=confidence,
            classification_rationale=rationale,
            received_at=msg.received_at,
        )
    )


async def _contact_hash_for(session: AsyncSession, outreach: Outreach) -> str | None:
    member = await session.get(CampaignContact, outreach.campaign_contact_id)
    contact = await session.get(Contact, member.contact_id) if member else None
    return contact.normalized_email_hash if contact else None


async def poll_once(
    session: AsyncSession,
    *,
    provider: InboundProvider,
    connection: ProviderConnection,
    pepper: bytes,
    fernet: Fernet,
    clock: Clock,
) -> dict[str, int]:
    """One polling cycle. Idempotent; safe against duplicate/reordered delivery."""
    counts = {
        "replies": 0,
        "unsubscribes": 0,
        "ooo": 0,
        "hard_bounces": 0,
        "soft_bounces": 0,
        "quarantined": 0,
        "paused_review": 0,
        "ignored": 0,
    }
    if connection.history_id is None:
        # First ever poll: pin the cursor at "now" — we never import history.
        connection.history_id = await provider.current_cursor()
        connection.last_poll_at = clock.now()
        return counts

    try:
        batch = await provider.fetch_inbound(connection.history_id)
    except CursorExpiredError:
        # ARCH §14: watermark fallback when the history cursor is too old
        watermark = connection.last_poll_at or clock.now()
        batch = await provider.fetch_inbound_since(watermark)

    for msg in batch.messages:
        if not await _record_event(session, provider.name, msg, "received"):
            counts["ignored"] += 1  # duplicate poll delivery
            continue
        await _handle_message(
            session,
            msg=msg,
            provider=provider,
            pepper=pepper,
            fernet=fernet,
            clock=clock,
            counts=counts,
        )

    connection.history_id = batch.new_cursor
    connection.last_poll_at = clock.now()
    return counts


async def _handle_message(
    session: AsyncSession,
    *,
    msg: InboundMsg,
    provider: InboundProvider,
    pepper: bytes,
    fernet: Fernet,
    clock: Clock,
    counts: dict[str, int],
) -> None:
    outreach = await _header_match(session, msg) or await _thread_match(session, msg)
    confidence: MatchConfidence = "high" if outreach is not None else "low"

    if msg.is_dsn_hint and msg.dsn is not None:
        await _handle_dsn(
            session, msg=msg, outreach=outreach, provider=provider, pepper=pepper, counts=counts
        )
        return

    if outreach is None:
        # §15 item 3: subject+domain heuristic (covers alias senders)
        outreach, confidence = await _heuristic_match(session, msg, fernet)

    if outreach is None:
        if confidence == "ambiguous":
            # §15 item 4: never auto-classify, never auto-continue.
            thread = await _ensure_thread(session, msg, outreach_id=None, state="paused_review")
            await _store(
                session,
                msg,
                outreach_id=None,
                classification="ambiguous",
                pepper=pepper,
                confidence=0.0,
                rationale="multiple or domain-mismatched subject candidates",
                thread_db_id=thread.id,
            )
            await audit.record(
                session,
                actor="system:worker:inbound",
                action="inbound.paused_review",
                entity_type="conversation_thread",
                entity_id=thread.id,
                detail={"provider_msg": msg.provider_message_id},
            )
            counts["paused_review"] += 1
        else:
            counts["ignored"] += 1  # unrelated personal mail — untouched
        return

    classification = reply_classifier.classify(
        f"{msg.subject} {msg.snippet}", from_address=msg.from_address
    )

    if classification.kind == "bounce":
        # Mailer-daemon notice without a parsed DSN payload: quarantine, never guess.
        thread = await _ensure_thread(session, msg, outreach_id=outreach.id, state="paused_review")
        await _store(
            session,
            msg,
            outreach_id=outreach.id,
            classification="bounce_unmatched",
            pepper=pepper,
            confidence=classification.confidence,
            rationale=classification.rationale,
            thread_db_id=thread.id,
        )
        counts["quarantined"] += 1
        await audit.record(
            session,
            actor="system:worker:inbound",
            action="inbound.bounce_unmatched",
            entity_type="outreach",
            entity_id=outreach.id,
            detail={"provider_msg": msg.provider_message_id},
        )
        return

    if classification.kind == "ooo":
        # D18: pause the outreach, route to review — do NOT mark REPLIED and do NOT
        # cancel the follow-up; move it into the next allowed window (+1 week).
        thread = await _ensure_thread(session, msg, outreach_id=outreach.id, state="paused_review")
        await _store(
            session,
            msg,
            outreach_id=outreach.id,
            classification="ooo",
            pepper=pepper,
            confidence=classification.confidence,
            rationale=classification.rationale,
            thread_db_id=thread.id,
        )
        followup = await followup_service.active_followup(session, outreach.id)
        if followup is not None or await followup_service.has_planned(session, outreach.id):
            member = await session.get(CampaignContact, outreach.campaign_contact_id)
            contact = await session.get(Contact, member.contact_id) if member else None
            if contact is not None:
                await followup_service.defer_by_business_days(
                    session, outreach_id=outreach.id, days=7, contact=contact, clock=clock
                )
        session.add(
            DeliveryEvent(
                outreach_id=outreach.id,
                kind="ooo",
                provider=provider.name,
                external_key=f"ooo:{msg.provider_message_id}",
            )
        )
        counts["ooo"] += 1
        await audit.record(
            session,
            actor="system:worker:inbound",
            action="inbound.ooo_paused",
            entity_type="outreach",
            entity_id=outreach.id,
            detail={"provider_msg": msg.provider_message_id},
        )
        return

    # reply and unsubscribe both end the automation (REPLIED / DO_NOT_CONTACT)
    wants_out = classification.kind == "unsubscribe"
    matched_low = confidence == "low"

    if matched_low:
        # ARCH §15 item 4 + D19: a low-confidence (heuristic) match is NEVER
        # auto-classified and NEVER auto-continued. Route to human review — the
        # owner confirms attribution before any suppression/state change happens.
        thread = await _ensure_thread(session, msg, outreach_id=outreach.id, state="paused_review")
        await _store(
            session,
            msg,
            outreach_id=outreach.id,
            classification="ambiguous",
            pepper=pepper,
            confidence=classification.confidence,
            rationale=f"heuristic match; classifier saw {classification.kind}",
            thread_db_id=thread.id,
        )
        await audit.record(
            session,
            actor="system:worker:inbound",
            action="inbound.paused_review",
            entity_type="conversation_thread",
            entity_id=thread.id,
            detail={
                "provider_msg": msg.provider_message_id,
                "outreach_id": str(outreach.id),
                "candidate": classification.kind,
            },
        )
        counts["paused_review"] += 1
        return

    thread = await _ensure_thread(session, msg, outreach_id=outreach.id, state="active")
    await _store(
        session,
        msg,
        outreach_id=outreach.id,
        classification="unsubscribe" if wants_out else "reply",
        pepper=pepper,
        confidence=classification.confidence,
        rationale=classification.rationale,
        thread_db_id=thread.id,
    )
    if outreach.state in REPLIABLE_STATES:
        if wants_out:
            outreach.state = OutreachState.DO_NOT_CONTACT
            member_hash = await _contact_hash_for(session, outreach)
            if member_hash:
                await _suppress(
                    session,
                    contact_hash=member_hash,
                    reason="unsubscribe",
                    source="reply_keyword",
                )
            await followup_service.cancel_all(
                session,
                outreach.id,
                FollowupState.CANCELLED_UNSUBSCRIBE,
                "system:worker:inbound",
            )
            counts["unsubscribes"] += 1
        else:
            outreach.state = OutreachState.REPLIED
            await followup_service.cancel_all(
                session, outreach.id, FollowupState.CANCELLED_REPLY, "system:worker:inbound"
            )
            counts["replies"] += 1
        session.add(
            DeliveryEvent(
                outreach_id=outreach.id,
                kind="unsubscribe_keyword" if wants_out else "reply",
                provider=provider.name,
                external_key=f"reply:{msg.provider_message_id}",
            )
        )
        await audit.record(
            session,
            actor="system:worker:inbound",
            action=f"inbound.{'unsubscribe' if wants_out else 'reply'}",
            entity_type="outreach",
            entity_id=outreach.id,
            detail={"provider_msg": msg.provider_message_id, "match": confidence},
        )


async def _handle_dsn(
    session: AsyncSession,
    *,
    msg: InboundMsg,
    outreach: Outreach | None,
    provider: InboundProvider,
    pepper: bytes,
    counts: dict[str, int],
) -> None:
    dsn = msg.dsn
    assert dsn is not None
    target = outreach
    if target is None and dsn.original_message_id:
        target = await session.scalar(
            select(Outreach).where(Outreach.rfc_message_id == dsn.original_message_id.strip())
        )
    if target is None:
        thread = await _ensure_thread(session, msg, outreach_id=None, state="paused_review")
        await _store(
            session,
            msg,
            outreach_id=None,
            classification="dsn_unmatched",
            pepper=pepper,
            thread_db_id=thread.id,
        )
        counts["quarantined"] += 1  # never guess (ARCH §9.3)
        return
    kind = "dsn_hard" if dsn.is_hard else "dsn_soft"
    session.add(
        DeliveryEvent(
            outreach_id=target.id,
            kind=kind,
            provider=provider.name,
            external_key=f"dsn:{msg.provider_message_id}",
        )
    )
    if dsn.is_hard:
        target.state = OutreachState.BOUNCED
        member_hash = await _contact_hash_for(session, target)
        if member_hash:
            await _suppress(session, contact_hash=member_hash, reason="hard_bounce", source="dsn")
        await followup_service.cancel_all(
            session, target.id, FollowupState.CANCELLED_BOUNCE, "system:worker:inbound"
        )
        counts["hard_bounces"] += 1
    else:
        counts["soft_bounces"] += 1
    thread = await _ensure_thread(session, msg, outreach_id=target.id, state="active")
    await _store(
        session,
        msg,
        outreach_id=target.id,
        classification=kind,
        pepper=pepper,
        thread_db_id=thread.id,
    )
    await audit.record(
        session,
        actor="system:worker:inbound",
        action=f"inbound.{kind}",
        entity_type="outreach",
        entity_id=target.id,
        detail={"status": dsn.status, "provider_msg": msg.provider_message_id},
    )

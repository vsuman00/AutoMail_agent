"""Inbound polling: replies, DSN bounces, unsubscribe keywords (ARCH §12 step 9;
ADR-011). Privacy rule: messages that don't match any outreach are NEVER stored
or classified — the owner's personal inbox stays untouched. Every terminal
outcome (reply/unsubscribe/hard bounce) cancels pending follow-ups (ARCH §11.3).
"""

import re
import uuid

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import email_hash
from app.db.models import (
    DeliveryEvent,
    InboundMessage,
    InboxEvent,
    Outreach,
    ProviderConnection,
    SuppressionEntry,
)
from app.domain import audit
from app.domain.states import FollowupState, OutreachState
from app.providers.base import InboundMessage as InboundMsg
from app.providers.base import InboundProvider
from app.providers.errors import CursorExpiredError
from app.services import followup_service

UNSUBSCRIBE_RE = re.compile(
    r"\b(unsubscribe|stop ( emailing|these emails|contacting)|remove me|"
    r"opt[\s-]?out|do not contact|take me off)\b",
    re.IGNORECASE,
)

REPLIABLE_STATES = {
    OutreachState.PROVIDER_ACCEPTED,
    OutreachState.DELIVERY_PENDING,
    OutreachState.ASSUMED_DELIVERED,
    OutreachState.SCHEDULED,
    OutreachState.SENDING,
}


async def _match_outreach(session: AsyncSession, msg: InboundMsg) -> Outreach | None:
    """Header match, then provider threadId (ARCH §15 precedence). Heuristic
    subject matching is Phase 3 — low-confidence matches never auto-act."""
    candidates = {*msg.references} | ({msg.in_reply_to} if msg.in_reply_to else set())
    candidates = {c.strip() for c in candidates if c}
    if candidates:
        hit = await session.scalar(select(Outreach).where(Outreach.rfc_message_id.in_(candidates)))
        if hit is not None:
            return hit
    if msg.thread_id:
        matched: Outreach | None = await session.scalar(
            select(Outreach).where(Outreach.thread_id == msg.thread_id)
        )
        return matched
    return None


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
    outreach_id: uuid.UUID | None,
    classification: str,
    pepper: bytes,
) -> None:
    addr = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", msg.from_address)
    session.add(
        InboundMessage(
            provider_message_id=msg.provider_message_id,
            thread_id=msg.thread_id,
            outreach_id=outreach_id,
            in_reply_to=msg.in_reply_to,
            from_hash=email_hash(pepper, addr.group(0).casefold()) if addr else "unknown",
            classification=classification,
            received_at=msg.received_at,
        )
    )


async def _contact_hash_for(session: AsyncSession, outreach: Outreach) -> str | None:
    from app.db.models import CampaignContact, Contact

    member = await session.get(CampaignContact, outreach.campaign_contact_id)
    contact = await session.get(Contact, member.contact_id) if member else None
    return contact.normalized_email_hash if contact else None


async def poll_once(
    session: AsyncSession,
    *,
    provider: InboundProvider,
    connection: ProviderConnection,
    pepper: bytes,
    clock: Clock,
) -> dict[str, int]:
    """One polling cycle. Idempotent; safe against duplicate/reordered delivery."""
    counts = {
        "replies": 0,
        "unsubscribes": 0,
        "hard_bounces": 0,
        "soft_bounces": 0,
        "quarantined": 0,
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
        outreach = await _match_outreach(session, msg)

        if msg.is_dsn_hint and msg.dsn is not None:
            dsn = msg.dsn
            target = outreach
            if target is None and dsn.original_message_id:
                target = await session.scalar(
                    select(Outreach).where(
                        Outreach.rfc_message_id == dsn.original_message_id.strip()
                    )
                )
            if target is None:
                await _store(session, msg, None, "dsn_unmatched", pepper)
                counts["quarantined"] += 1  # never guess (ARCH §9.3)
                continue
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
                    await _suppress(
                        session, contact_hash=member_hash, reason="hard_bounce", source="dsn"
                    )
                await followup_service.cancel_all(
                    session, target.id, FollowupState.CANCELLED_BOUNCE, "system:worker:inbound"
                )
                counts["hard_bounces"] += 1
            else:
                counts["soft_bounces"] += 1
            await _store(session, msg, target.id, kind, pepper)
            await audit.record(
                session,
                actor="system:worker:inbound",
                action=f"inbound.{kind}",
                entity_type="outreach",
                entity_id=target.id,
                detail={"status": dsn.status, "provider_msg": msg.provider_message_id},
            )
            continue

        if outreach is None:
            counts["ignored"] += 1  # unrelated personal mail — untouched
            continue

        wants_out = bool(UNSUBSCRIBE_RE.search(msg.snippet or msg.subject))
        await _store(
            session,
            msg,
            outreach.id,
            "unsubscribe_keyword" if wants_out else "reply",
            pepper,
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
                action="inbound.unsubscribe" if wants_out else "inbound.reply",
                entity_type="outreach",
                entity_id=outreach.id,
                detail={"provider_msg": msg.provider_message_id},
            )

    connection.history_id = batch.new_cursor
    connection.last_poll_at = clock.now()
    return counts

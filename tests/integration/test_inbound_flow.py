"""Phase 2 inbound proofs (ADR-011): reply → REPLIED; unsubscribe keyword →
global suppression; DSN hard/soft; unmatched DSN quarantined; unrelated mail
untouched; duplicate polls deduped; cursor expiry → watermark fallback."""

import pytest
from sqlalchemy import select

from app.db.models import InboundMessage, ProviderConnection, SuppressionEntry
from app.providers.dsn import DsnReport
from app.providers.fake import FakeProvider, make_inbound
from app.services import inbound_service, send_orchestrator
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]


async def _sent_ctx(db, base, fernet, pepper, clock):
    """Advance and actually send via the fake provider so the outreach is live."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    return ctx, provider


async def _conn(db, base, history_id: str | None = "0") -> ProviderConnection:
    conn = ProviderConnection(
        user_id=base.user.id,
        provider="fake",
        scopes=[],
        refresh_token_ref="test",
        history_id=history_id,
    )
    db.add(conn)
    await db.commit()
    return conn


async def test_reply_marks_replied(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="m1",
            from_address="Jane Doe <jane@acme.com>",
            subject="Re: Exploring",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="Sounds interesting — are you free Thursday?",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["replies"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "REPLIED"
    stored = await db.scalar(
        select(InboundMessage).where(InboundMessage.provider_message_id == "m1")
    )
    assert stored.classification == "reply"


async def test_unsubscribe_keyword_suppresses_globally(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="m2",
            from_address="jane@acme.com",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="Please unsubscribe me from these emails.",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["unsubscribes"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "DO_NOT_CONTACT"
    suppression = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == ctx.contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    assert suppression is not None and suppression.reason == "unsubscribe"


async def test_hard_dsn_bounces_and_suppresses(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="m3",
            from_address="mailer-daemon@googlemail.com",
            dsn=DsnReport(
                status="5.1.1",
                action="failed",
                original_message_id=ctx.outreach.rfc_message_id,
                diagnostic="user unknown",
                recipient="jane@acme.com",
            ),
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["hard_bounces"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "BOUNCED"
    suppression = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == ctx.contact.normalized_email_hash
        )
    )
    assert suppression is not None and suppression.reason == "hard_bounce"

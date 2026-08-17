"""Inbound edge proofs: soft DSN, unmatched DSN quarantine, unrelated mail
privacy, poll dedup, cursor-expiry fallback, first-poll cursor pinning."""

import pytest
from sqlalchemy import func, select

from app.db.models import InboundMessage
from app.providers.dsn import DsnReport
from app.providers.fake import FakeProvider, make_inbound
from app.services import inbound_service, send_orchestrator
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]


async def _sent_ctx(db, base, fernet, pepper, clock):
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    return ctx, provider


async def _conn(db, base, history_id="0"):
    from app.db.models import ProviderConnection

    conn = ProviderConnection(
        user_id=base.user.id,
        provider="fake",
        scopes=[],
        refresh_token_ref="t",
        history_id=history_id,
    )
    db.add(conn)
    await db.commit()
    return conn


async def test_soft_dsn_records_event_but_keeps_state(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="s1",
            from_address="mailer-daemon@googlemail.com",
            dsn=DsnReport(
                status="4.2.2",
                action="delayed",
                original_message_id=ctx.outreach.rfc_message_id,
                diagnostic="mailbox full",
                recipient="jane@acme.com",
            ),
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert counts["soft_bounces"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_ACCEPTED"  # soft bounces don't kill outreach


async def test_unmatched_dsn_quarantined_never_guessed(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="s2",
            from_address="mailer-daemon@googlemail.com",
            dsn=DsnReport(
                status="5.1.1",
                action="failed",
                original_message_id="<nobody-we-sent@automail.local>",
                diagnostic=None,
                recipient="ghost@nowhere.io",
            ),
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert counts["quarantined"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_ACCEPTED"  # untouched
    stored = await db.scalar(
        select(InboundMessage).where(InboundMessage.provider_message_id == "s2")
    )
    assert stored.classification == "dsn_unmatched" and stored.outreach_id is None


async def test_unrelated_personal_mail_untouched(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="s3",
            from_address="mom@family.net",
            subject="Sunday lunch?",
            snippet="bring dessert",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert counts["ignored"] == 1
    assert (
        await db.scalar(select(func.count()).select_from(InboundMessage))
    ) == 0  # privacy: nothing stored
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == "PROVIDER_ACCEPTED"


async def test_duplicate_poll_is_deduped(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base)
    provider.inbox.append(
        make_inbound(
            message_id="s4",
            from_address="jane@acme.com",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="interested!",
        )
    )
    await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    # provider redelivers (stale cursor replay)
    conn.history_id = "0"
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert counts["replies"] == 0 and counts["ignored"] == 1


async def test_cursor_expiry_falls_back_to_watermark(db, base, fernet, pepper, clock) -> None:
    ctx, provider = await _sent_ctx(db, base, fernet, pepper, clock)
    conn = await _conn(db, base, history_id="expired")
    conn.last_poll_at = clock.now()
    provider.inbox.append(
        make_inbound(
            message_id="s5",
            from_address="jane@acme.com",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="yes let's talk",
            received_at=clock.now(),
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert counts["replies"] == 1  # watermark path still caught it
    assert conn.history_id == "1"


async def test_first_poll_only_pins_cursor(db, base, fernet, pepper, clock) -> None:
    provider = FakeProvider()
    provider.inbox.append(make_inbound(message_id="old", from_address="x@y.z"))
    conn = await _conn(db, base, history_id=None)
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    assert all(v == 0 for v in counts.values())
    assert conn.history_id == "1"  # history never imported

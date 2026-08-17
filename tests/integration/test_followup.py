"""Phase 3 follow-up proofs (ARCH §11.3): planned on accept, sent in-thread with
RFC threading headers, cancelled by reply, and the reply/follow-up race decided
by the gate — a DUE follow-up never sends into a thread that already replied."""

import pytest
from sqlalchemy import select

from app.db.models import FollowupSchedule, ProviderConnection
from app.domain.states import FollowupState, OutreachState
from app.providers.fake import FakeProvider, make_inbound
from app.services import followup_service, inbound_service, send_orchestrator
from app.services.send_orchestrator import GateError
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]


async def _enable_followups(db, ctx, base) -> None:
    """Authorize the campaign for exactly one follow-up from the seed template."""
    ctx.campaign.max_followups = 1
    ctx.campaign.followup_template_version_id = base.tv.id  # linted + active
    await db.commit()


async def _send_initial(db, ctx, fernet, clock) -> FakeProvider:
    provider = FakeProvider()
    attempt = await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted"
    return provider


async def _schedule(db, outreach_id) -> FollowupSchedule:
    schedule = await db.scalar(
        select(FollowupSchedule).where(FollowupSchedule.outreach_id == outreach_id)
    )
    assert schedule is not None
    return schedule


async def _make_due(db, schedule: FollowupSchedule, clock) -> None:
    schedule.state = FollowupState.DUE
    schedule.due_at = clock.now()
    await db.commit()


async def test_followup_scheduled_on_accept(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await _enable_followups(db, ctx, base)
    provider = await _send_initial(db, ctx, fernet, clock)
    assert len(provider.calls) == 1
    schedule = await _schedule(db, ctx.outreach.id)
    assert schedule.state == FollowupState.PLANNED
    assert schedule.stage == "followup_1"
    assert schedule.due_at > clock.now()  # 3 business days out, never immediate


async def test_followup_sends_in_thread(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await _enable_followups(db, ctx, base)
    provider = await _send_initial(db, ctx, fernet, clock)
    schedule = await _schedule(db, ctx.outreach.id)
    await _make_due(db, schedule, clock)
    attempt = await send_orchestrator.execute_followup_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted"
    assert len(provider.calls) == 2
    follow_call = provider.calls[1]
    assert follow_call.in_reply_to == ctx.outreach.rfc_message_id
    assert follow_call.references == (ctx.outreach.rfc_message_id,)
    assert follow_call.thread_id is not None
    await db.refresh(ctx.outreach)
    assert ctx.outreach.followup_count == 1
    assert ctx.outreach.state == OutreachState.PROVIDER_ACCEPTED
    await db.refresh(schedule)
    assert schedule.state == FollowupState.SENT


async def test_reply_cancels_followup(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await _enable_followups(db, ctx, base)
    provider = await _send_initial(db, ctx, fernet, clock)
    schedule = await _schedule(db, ctx.outreach.id)
    await _make_due(db, schedule, clock)
    connection = ProviderConnection(
        user_id=base.user.id,
        provider="fake",
        scopes=[],
        refresh_token_ref="test",
        history_id="0",
    )
    db.add(connection)
    await db.commit()
    provider.inbox.append(
        make_inbound(
            message_id="reply-1",
            from_address="jane@acme.com",
            subject="Re: Exploring",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="Sounds interesting — are you free Thursday?",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=connection, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["replies"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.REPLIED
    await db.refresh(schedule)
    assert schedule.state == FollowupState.CANCELLED_REPLY


async def test_race_followup_after_reply(db, base, fernet, pepper, clock) -> None:
    """The inbound worker won the race: the follow-up gate must refuse, cancel
    the plan, and never call the provider."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await _enable_followups(db, ctx, base)
    provider = await _send_initial(db, ctx, fernet, clock)
    schedule = await _schedule(db, ctx.outreach.id)
    await _make_due(db, schedule, clock)
    ctx.outreach.state = OutreachState.REPLIED  # inbound worker got there first
    await db.commit()
    with pytest.raises(GateError, match="outreach_not_accepting_followup"):
        await send_orchestrator.execute_followup_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    assert len(provider.calls) == 1  # only the initial send happened
    await db.refresh(schedule)
    assert schedule.state == FollowupState.CANCELLED_REPLY


async def test_no_followup_when_max_zero(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.max_followups = 0
    ctx.campaign.followup_template_version_id = base.tv.id
    await db.commit()
    planned = await followup_service.schedule_followup(
        db, outreach=ctx.outreach, campaign=ctx.campaign, contact=ctx.contact, clock=clock
    )
    assert planned is None
    assert (
        await db.scalar(
            select(FollowupSchedule).where(FollowupSchedule.outreach_id == ctx.outreach.id)
        )
        is None
    )

"""Reply/follow-up race suite (Gate 3 criterion + plan Phase 3 §1.5, marked
`failure`).

Proofs:
- reply landing while a follow-up is DUE ⇒ cancel, zero extra provider calls
- reply arriving after the follow-up already left ⇒ REPLIED, truth preserved
- OOO reply ⇒ follow-up rescheduled later (never burst, never cancelled)
- ambiguous heuristic match ⇒ paused_review, outreach + follow-up untouched
- low-confidence alias match NEVER auto-acts (D19)
- out-of-order history: bounce processed first makes a later reply no-op-repliable
"""

import asyncio

import pytest
from sqlalchemy import select

from app.db.models import (
    Approval,
    ConversationThread,
    FollowupSchedule,
    InboundMessage,
    MessageDraft,
    ProviderConnection,
)
from app.domain.states import FollowupState, OutreachState
from app.providers.dsn import DsnReport
from app.providers.fake import FakeProvider, make_inbound
from app.services import approval_service, inbound_service, send_orchestrator
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.failure, pytest.mark.integration]


async def test_concurrent_draft_decisions_have_one_immutable_result(
    db, db_factory, base, fernet, pepper, clock
) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.outreach.state = OutreachState.READY_FOR_REVIEW
    revision = MessageDraft(
        outreach_id=ctx.outreach.id,
        subject_enc=ctx.draft.subject_enc,
        body_enc=ctx.draft.body_enc,
        content_hash=ctx.draft.content_hash,
        stage="initial",
        origin="deterministic",
    )
    db.add(revision)
    await db.commit()

    async def decide_in_new_session(decision: str):
        async with db_factory() as session:
            draft = await session.get(MessageDraft, revision.id)
            outreach = await session.get(type(ctx.outreach), ctx.outreach.id)
            assert draft is not None and outreach is not None
            result = await approval_service.decide(
                session,
                draft=draft,
                outreach=outreach,
                decision=decision,
                decided_by="user:owner",
                clock=clock,
            )
            await session.commit()
            return result.id

    results = await asyncio.gather(
        decide_in_new_session("approved"), decide_in_new_session("approved")
    )
    approvals = (await db.scalars(select(Approval).where(Approval.draft_id == revision.id))).all()
    assert len(approvals) == 1
    assert len(set(results)) == 1

    async with db_factory() as session:
        draft = await session.get(MessageDraft, revision.id)
        outreach = await session.get(type(ctx.outreach), ctx.outreach.id)
        assert draft is not None and outreach is not None
        with pytest.raises(approval_service.ApprovalError, match="approval_conflict"):
            await approval_service.decide(
                session,
                draft=draft,
                outreach=outreach,
                decision="rejected",
                decided_by="user:owner",
                clock=clock,
            )


async def _sent_with_followup(db, base, fernet, pepper, clock):
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.max_followups = 1
    ctx.campaign.followup_template_version_id = base.tv.id
    await db.commit()
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    conn = ProviderConnection(
        user_id=base.user.id,
        provider="fake",
        scopes=[],
        refresh_token_ref="t",
        history_id="0",
    )
    db.add(conn)
    await db.commit()
    return ctx, provider, conn


async def _due(db, ctx, clock) -> FollowupSchedule:
    schedule = await db.scalar(
        select(FollowupSchedule).where(FollowupSchedule.outreach_id == ctx.outreach.id)
    )
    assert schedule is not None
    schedule.state = FollowupState.DUE
    schedule.due_at = clock.now()
    await db.commit()
    return schedule


async def _approve_due_followup(db, ctx, provider, fernet, clock) -> None:
    with pytest.raises(send_orchestrator.FollowupApprovalRequired):
        await send_orchestrator.execute_followup_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    draft = await db.scalar(
        select(MessageDraft).where(
            MessageDraft.outreach_id == ctx.outreach.id, MessageDraft.stage == "followup_1"
        )
    )
    assert draft is not None
    await approval_service.decide(
        db,
        draft=draft,
        outreach=ctx.outreach,
        decision="approved",
        decided_by="user:owner",
        clock=clock,
    )
    await db.commit()


async def test_reply_while_due_followup_never_sends(db, base, fernet, pepper, clock) -> None:
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    schedule = await _due(db, ctx, clock)
    provider.inbox.append(
        make_inbound(
            message_id="r1",
            from_address="jane@acme.com",
            subject="Re: Exploring Talent Partner roles at Acme Corp",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="let's talk",
        )
    )
    await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    await db.refresh(ctx.outreach)
    await db.refresh(schedule)
    assert ctx.outreach.state == OutreachState.REPLIED
    assert schedule.state == FollowupState.CANCELLED_REPLY
    assert len(provider.calls) == 1  # the DUE follow-up never went out


async def test_reply_after_followup_sent_keeps_truth(db, base, fernet, pepper, clock) -> None:
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    schedule = await _due(db, ctx, clock)
    await _approve_due_followup(db, ctx, provider, fernet, clock)
    attempt = await send_orchestrator.execute_followup_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    assert attempt.result == "accepted" and len(provider.calls) == 2
    provider.inbox.append(
        make_inbound(
            message_id="r2",
            from_address="jane@acme.com",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="thanks, we are moving forward",
        )
    )
    await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.REPLIED  # terminal, conversation is manual now
    await db.refresh(schedule)
    assert schedule.state == FollowupState.SENT  # already ran — race decided by the gate


async def test_oo_reschedules_followup_later(db, base, fernet, pepper, clock) -> None:
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    schedule = await _due(db, ctx, clock)
    original_due = schedule.due_at
    provider.inbox.append(
        make_inbound(
            message_id="ooo1",
            from_address="jane@acme.com",
            subject="Automatic reply: Re: Exploring",
            in_reply_to=ctx.outreach.rfc_message_id,
            snippet="I am out of the office until next week",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["ooo"] == 1
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state != OutreachState.REPLIED  # D18: pause, never terminate
    await db.refresh(schedule)
    assert schedule.state == FollowupState.PLANNED
    assert schedule.due_at > original_due  # rescheduled forward — never burst


async def test_ambiguous_subject_match_pauses_without_autoaction(
    db, base, fernet, pepper, clock
) -> None:
    """No headers, subject matches a sent outreach but the domain does not —
    heuristic is ambiguous ⇒ paused_review; nothing auto-continues (D19)."""
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    schedule = await _due(db, ctx, clock)
    provider.inbox.append(
        make_inbound(
            message_id="amb1",
            from_address="someone@unrelated-domain.test",
            subject="Re: Exploring Talent Partner roles at Acme Corp",
            snippet="who is this?",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["paused_review"] == 1 and counts["replies"] == 0
    thread = await db.scalar(
        select(ConversationThread).where(ConversationThread.state == "paused_review")
    )
    assert thread is not None
    stored = await db.scalar(
        select(InboundMessage).where(InboundMessage.provider_message_id == "amb1")
    )
    assert stored.classification == "ambiguous"
    await db.refresh(ctx.outreach)
    await db.refresh(schedule)
    assert ctx.outreach.state == OutreachState.PROVIDER_ACCEPTED  # untouched
    assert schedule.state == FollowupState.DUE  # follow-up untouched too


async def test_low_confidence_alias_match_never_auto_replies(
    db, base, fernet, pepper, clock
) -> None:
    """§15 item 3: subject AND domain match, but no headers/thread — low
    confidence. D19: never auto-classify, never auto-continue ⇒ paused_review."""
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    schedule = await _due(db, ctx, clock)
    provider.inbox.append(
        make_inbound(
            message_id="alias1",
            from_address="recruiter@acme.com",  # same domain, different mailbox
            subject="RE: Exploring Talent Partner roles at Acme Corp",
            snippet="forwarding to hiring manager, she will reply",
        )
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["paused_review"] == 1 and counts["replies"] == 0
    await db.refresh(ctx.outreach)
    await db.refresh(schedule)
    assert ctx.outreach.state == OutreachState.PROVIDER_ACCEPTED
    assert schedule.state == FollowupState.DUE  # automation did not continue or stop


async def test_out_of_order_bounce_then_reply(db, base, fernet, pepper, clock) -> None:
    """A hard DSN arrives first (out-of-order), then the recruiter's reply.
    Bounce is terminal; the later reply must not re-transition or double-count."""
    ctx, provider, conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    await _due(db, ctx, clock)
    provider.inbox.extend(
        [
            make_inbound(
                message_id="dsn1",
                from_address="mailer-daemon@googlemail.com",
                dsn=DsnReport(
                    status="5.1.1",
                    action="failed",
                    original_message_id=ctx.outreach.rfc_message_id,
                    diagnostic="user unknown",
                    recipient="recruiter@acme.com",
                ),
            ),
            make_inbound(
                message_id="late1",
                from_address="recruiter@acme.com",
                in_reply_to=ctx.outreach.rfc_message_id,
                snippet="sorry, my previous address bounced",
            ),
        ]
    )
    counts = await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    assert counts["hard_bounces"] == 1 and counts["replies"] == 0
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.BOUNCED
    stored = await db.scalar(
        select(InboundMessage).where(InboundMessage.provider_message_id == "late1")
    )
    assert stored.outreach_id == ctx.outreach.id  # still attributed for the record


async def test_gate_refuses_stale_due_after_pause(db, base, fernet, pepper, clock) -> None:
    """Scheduler defers a paused campaign's follow-up; if a job slips through, the
    gate (single tx of truth) still refuses — defense in depth (ADR-013)."""
    from app.services.send_orchestrator import GateError

    ctx, provider, _conn = await _sent_with_followup(db, base, fernet, pepper, clock)
    await _due(db, ctx, clock)
    ctx.campaign.state = "PAUSED"
    await db.commit()
    with pytest.raises(GateError, match="campaign_not_running"):
        await send_orchestrator.execute_followup_send(
            db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
        )
    assert len(provider.calls) == 1  # zero follow-up provider calls

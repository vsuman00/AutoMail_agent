"""Phase 3 UI actions: DLQ replay (re-enters policy) and paused-review
resolution (human confirms attribution before any state change)."""

import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.clock import SystemClock
from app.core.config import Settings
from app.db.models import (
    Contact,
    ConversationThread,
    DeadLetterItem,
    FollowupSchedule,
    Job,
    MessageDraft,
    ProviderConnection,
    SuppressionEntry,
)
from app.domain.states import FollowupState, OutreachState
from app.main import create_app
from app.providers.fake import FakeProvider, make_inbound
from app.services import inbound_service, send_orchestrator
from app.workers.dev_runner import drain_jobs
from app.workers.handlers import build_handler, handle_followup
from app.workers.runner import run_once
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable, import_csv

pytestmark = [requires_db, pytest.mark.integration]


@pytest.fixture
async def api_app(settings: Settings, db_factory) -> FastAPI:
    """The real app, but with its session factory pointed at the test DB."""
    app = create_app(settings)
    app.state.session_factory = db_factory
    return app


@pytest.fixture
async def api(api_app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _send_handler(settings: Settings):
    return build_handler(
        "send",
        settings.model_copy(update={"sending_enabled": True}),
        send_provider=FakeProvider(),
        inbound_provider=FakeProvider(),
    )


async def _dead_letter_blocked_send(db, db_factory, base, fernet, pepper, clock) -> DeadLetterItem:
    """The campaign's own queued send hits a suppression → the handler gate-blocks
    it and the runner dead-letters it (PermanentJobError path). `advance_to_sendable`
    already enqueues `job:send:{outreach.id}:initial`; we only add the suppression."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    db.add(
        SuppressionEntry(
            email_hash=ctx.contact.normalized_email_hash,
            scope="email",
            reason="manual",
            source="operator_ui",
            created_by="user:owner",
        )
    )
    await db.commit()

    job = await db.scalar(
        select(Job).where(Job.idempotency_key == f"job:send:{ctx.outreach.id}:initial")
    )
    assert job is not None

    settings = Settings(env="dev", llm_mode="off")
    did = await run_once(
        db_factory, "send", worker_id="t", clock=clock, handler=_send_handler(settings)
    )
    assert did
    item = await db.scalar(select(DeadLetterItem).where(DeadLetterItem.state == "open"))
    assert item is not None and "suppressed" in item.error_class
    await db.refresh(job)
    assert job.status == "dead"
    return item


async def test_followup_api_approval_enqueues_exact_reviewed_job(
    db, base, fernet, pepper, clock, api
) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.max_followups = 1
    ctx.campaign.followup_template_version_id = base.tv.id
    await db.commit()
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    schedule = await db.scalar(
        select(FollowupSchedule).where(FollowupSchedule.outreach_id == ctx.outreach.id)
    )
    assert schedule is not None
    schedule.state = FollowupState.DUE
    schedule.due_at = clock.now()
    await db.commit()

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

    review_job = Job(
        queue="followup",
        payload={"outreach_id": str(ctx.outreach.id), "stage": "followup_1"},
        idempotency_key=f"review-only:{ctx.outreach.id}",
    )
    db.add(review_job)
    await db.flush()
    await handle_followup(
        db,
        review_job,
        settings=Settings(env="dev", llm_mode="off", sending_enabled=True),
        send_provider=provider,
    )
    assert len(provider.calls) == 1
    await db.commit()

    response = await api.post(
        f"/api/v1/drafts/{draft.id}/decision",
        json={"decision": "approved", "note": "reviewed follow-up"},
    )
    assert response.status_code == 200
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.FOLLOWUP_APPROVED
    job_key = f"job:followup:{ctx.outreach.id}:followup_1:draft:{draft.id}"
    job = await db.scalar(select(Job).where(Job.idempotency_key == job_key))
    assert job is not None
    assert job.payload["draft_id"] == str(draft.id)


async def test_campaign_api_returns_durable_selected_batch_operation(
    db, db_factory, base, fernet, pepper, clock, api, settings
) -> None:
    await import_csv(db, base, fernet, pepper, clock)
    await db.commit()
    contacts = (await db.scalars(select(Contact).order_by(Contact.display_name))).all()
    campaign_response = await api.post(
        "/api/v1/campaigns",
        json={
            "name": "api-preparation",
            "template_version_id": str(base.tv.id),
            "sending_identity_id": str(base.identity.id),
            "contact_ids": [str(contact.id) for contact in contacts],
        },
    )
    assert campaign_response.status_code == 201
    campaign_id = campaign_response.json()["id"]

    assert (
        await api.post(f"/api/v1/campaigns/{campaign_id}/action", json={"action": "validate"})
    ).status_code == 200
    assert (
        await api.post(f"/api/v1/campaigns/{campaign_id}/action", json={"action": "approve"})
    ).status_code == 200
    batch_response = await api.post(
        f"/api/v1/campaigns/{campaign_id}/batches",
        json={"contact_ids": [str(contacts[0].id)]},
    )
    assert batch_response.status_code == 201
    batch_id = batch_response.json()["id"]

    start_response = await api.post(
        f"/api/v1/campaigns/{campaign_id}/action",
        json={"action": "start", "batch_id": batch_id},
    )
    assert start_response.status_code == 200
    operation_id = start_response.json()["operation"]["id"]
    repeated_start = await api.post(
        f"/api/v1/campaigns/{campaign_id}/action",
        json={"action": "start", "batch_id": batch_id},
    )
    assert repeated_start.status_code == 200
    assert repeated_start.json()["operation"]["id"] == operation_id
    await drain_jobs(db_factory, settings, clock=SystemClock())

    detail = (await api.get(f"/api/v1/campaigns/{campaign_id}")).json()
    assert detail["batches"][0]["selected_count"] == 1
    assert len(detail["operations"]) == 1
    assert detail["operations"][0]["id"] == operation_id
    assert detail["operations"][0]["state"] == "succeeded"
    assert detail["operations"][0]["progress_done"] == 1
    assert len(detail["outreaches"]) == 1


async def test_dlq_replay_reenters_policy_and_is_blocked_again(
    db, db_factory, base, fernet, pepper, clock, api
) -> None:
    """Replay is explicit (API route), re-queues under a fresh idempotency key, and
    the replayed job runs the FULL gate again — a still-suppressed send is blocked
    a second time, proving replay never bypasses policy."""
    item = await _dead_letter_blocked_send(db, db_factory, base, fernet, pepper, clock)

    resp = await api.post(f"/ui/controls/dlq/{item.id}/replay")
    assert resp.status_code == 303
    await db.refresh(item)
    assert item.state == "replayed"

    replayed = await db.scalar(
        select(Job).where(Job.idempotency_key == f"dlq-replay:{item.id}:{item.attempts + 1}")
    )
    assert replayed is not None and replayed.queue == "send"

    # Test scaffolding: align run_at with the frozen clock (prod uses SystemClock,
    # where DB now() and the clock agree).
    now = clock.now()
    replayed.run_at = now
    replayed.visible_at = now
    await db.commit()

    settings = Settings(env="dev", llm_mode="off")
    did = await run_once(
        db_factory, "send", worker_id="t", clock=clock, handler=_send_handler(settings)
    )
    assert did
    second = await db.scalar(
        select(DeadLetterItem)
        .where(DeadLetterItem.state == "open")
        .order_by(DeadLetterItem.created_at.desc())
    )
    assert second is not None and "suppressed" in second.error_class
    total = int(await db.scalar(select(func.count()).select_from(DeadLetterItem)) or 0)
    assert total == 2  # original + replay — policy held both times


async def _paused_thread_from_alias(db, base, fernet, pepper, clock):
    """One alias-sender reply (subject + domain, no headers) ⇒ paused_review."""
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    ctx.campaign.max_followups = 1
    ctx.campaign.followup_template_version_id = base.tv.id
    await db.commit()
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    conn = ProviderConnection(
        user_id=base.user.id, provider="fake", scopes=[], refresh_token_ref="t", history_id="0"
    )
    db.add(conn)
    await db.commit()
    provider.inbox.append(
        make_inbound(
            message_id="alias-1",
            from_address="team@acme.com",  # right domain, different mailbox, no headers
            subject="Re: Exploring Talent Partner roles at Acme Corp",
            snippet="forwarded to Jane — she replies soon",
        )
    )
    await inbound_service.poll_once(
        db, provider=provider, connection=conn, pepper=pepper, fernet=fernet, clock=clock
    )
    await db.commit()
    thread = await db.scalar(
        select(ConversationThread).where(ConversationThread.state == "paused_review")
    )
    assert thread is not None
    return ctx, thread


async def test_paused_resolution_mark_replied(db, base, fernet, pepper, clock, api) -> None:
    ctx, thread = await _paused_thread_from_alias(db, base, fernet, pepper, clock)
    schedule = await db.scalar(
        select(FollowupSchedule).where(FollowupSchedule.outreach_id == ctx.outreach.id)
    )

    resp = await api.post(
        f"/ui/controls/paused/{thread.id}/resolve", data={"action": "mark_replied"}
    )
    assert resp.status_code == 303
    await db.refresh(thread)
    await db.refresh(ctx.outreach)
    assert thread.state == "active"
    assert ctx.outreach.state == OutreachState.REPLIED  # human confirmed attribution
    if schedule is not None:
        await db.refresh(schedule)
        assert schedule.state == FollowupState.CANCELLED_REPLY


async def test_paused_resolution_mark_unsubscribe_suppresses(
    db, base, fernet, pepper, clock, api
) -> None:
    ctx, thread = await _paused_thread_from_alias(db, base, fernet, pepper, clock)
    resp = await api.post(
        f"/ui/controls/paused/{thread.id}/resolve", data={"action": "mark_unsubscribe"}
    )
    assert resp.status_code == 303
    await db.refresh(ctx.outreach)
    assert ctx.outreach.state == OutreachState.DO_NOT_CONTACT
    suppression = await db.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == ctx.contact.normalized_email_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    assert suppression is not None and suppression.source == "paused_review_resolution"


async def test_paused_resolution_ignore_leaves_outreach(db, base, fernet, pepper, clock, api):
    ctx, thread = await _paused_thread_from_alias(db, base, fernet, pepper, clock)
    resp = await api.post(f"/ui/controls/paused/{thread.id}/resolve", data={"action": "ignore"})
    assert resp.status_code == 303
    await db.refresh(thread)
    await db.refresh(ctx.outreach)
    assert thread.state == "closed"
    assert ctx.outreach.state == OutreachState.PROVIDER_ACCEPTED  # untouched


async def test_missing_ids_redirect_not_crash(api) -> None:
    missing = uuid.uuid4()
    resp = await api.post(f"/ui/controls/dlq/{missing}/replay")
    assert resp.status_code == 303  # redirects, does not 500
    resp2 = await api.post(f"/ui/controls/paused/{missing}/resolve", data={"action": "ignore"})
    assert resp2.status_code == 303

"""Phase 6 observability proofs (ARCH §21): the funnel, queue/sync lag, delivery
rates and LLM cost are derived from real rows, and the documented alerts fire.

Alerts are advisory signals; the halts that actually stop sending are proven in
tests/integration/test_tripwire.py and test_gate.py.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.models import (
    AgentRun,
    DeadLetterItem,
    DeliveryEvent,
    Job,
    ProviderConnection,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SuppressionEntry,
    SyncAttempt,
    SyncConflict,
)
from app.domain import safety
from app.observability import alerts as alerts_module
from app.observability import metrics as metrics_module
from app.providers.fake import FakeProvider
from app.services import send_orchestrator
from tests.integration.conftest import requires_db
from tests.integration.helpers import advance_to_sendable

pytestmark = [requires_db, pytest.mark.integration]


@pytest.fixture
async def api_app(settings, db_factory) -> FastAPI:
    from app.main import create_app

    app = create_app(settings)
    app.state.session_factory = db_factory
    return app


@pytest.fixture
async def api(api_app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _snapshot(db, clock, budget: float = 2.0):
    return await metrics_module.snapshot(db, clock, daily_budget_usd=budget)


async def test_funnel_tracks_the_pipeline(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    provider = FakeProvider()
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=provider, fernet=fernet, clock=clock
    )
    snapshot = await _snapshot(db, clock)

    assert snapshot.funnel["imported"] >= 1
    assert snapshot.funnel["eligible"] >= 1
    assert snapshot.funnel["drafted"] >= 1
    assert snapshot.funnel["approved"] >= 1
    assert snapshot.funnel["sent"] == 1
    assert snapshot.funnel["campaigns_running"] >= 1
    # Delivery rates derive from attempts, not opens (D12).
    assert snapshot.delivery["accepted"] == 1.0
    assert snapshot.delivery["acceptance_rate"] == 1.0
    assert snapshot.delivery["bounce_rate"] == 0.0
    assert "open_rate" not in snapshot.flat()


async def test_queue_lag_counts_only_ready_jobs(db, base, clock) -> None:
    """A future-dated beat is not backlog; an overdue job is."""
    db.add(
        Job(
            queue="send",
            payload={},
            idempotency_key="ready-1",
            run_at=clock.now() - timedelta(hours=2),
            visible_at=clock.now() - timedelta(hours=2),
        )
    )
    db.add(
        Job(
            queue="scheduler",
            payload={"beat": True},
            idempotency_key="future-beat",
            run_at=clock.now() + timedelta(hours=1),
            visible_at=clock.now() + timedelta(hours=1),
        )
    )
    await db.commit()

    stats = {s.queue: s for s in await metrics_module.queue_stats(db, clock)}
    assert stats["send"].queued == 1
    assert stats["send"].lag_seconds == pytest.approx(7200, abs=5)
    assert stats["scheduler"].queued == 1
    assert stats["scheduler"].lag_seconds == 0.0  # not due yet ⇒ not lag

    alerts = await alerts_module.evaluate(db, await _snapshot(db, clock), clock)
    backlog = [a for a in alerts if a.name == "queue_backlog"]
    assert backlog and backlog[0].severity == "warning"
    assert "send" in backlog[0].detail


async def test_sync_metrics_and_drift_alerts(db, base, clock) -> None:
    connection = SpreadsheetConnection(user_id=base.user.id, provider="google_sheets")
    db.add(connection)
    await db.flush()
    document = SpreadsheetDocument(
        user_id=base.user.id,
        connection_id=connection.id,
        external_id="sheet-metrics",
        sheet_tab="Sheet1",
        header_map={"email": "A"},
        sync_state="pending",
        last_sync_at=clock.now() - timedelta(days=2),
    )
    db.add(document)
    await db.flush()
    mapping = SpreadsheetRowMapping(document_id=document.id, external_row_id="r1", state="active")
    db.add(mapping)
    await db.flush()
    db.add(
        SyncAttempt(
            document_id=document.id,
            row_mapping_id=mapping.id,
            idempotency_key="sheet-sync:pending:1",
            result="pending",
            error_class="sheet_unavailable",
        )
    )
    db.add(
        SyncConflict(
            document_id=document.id,
            row_mapping_id=mapping.id,
            field="send_status",
            sheet_value="FORGED",
            platform_value="",
        )
    )
    await db.commit()

    snapshot = await _snapshot(db, clock)
    assert snapshot.sync["documents"] == 1
    assert snapshot.sync["documents_pending"] == 1
    assert snapshot.sync["attempts_pending"] == 1
    assert snapshot.sync["conflicts_open"] == 1
    assert snapshot.sync["lag_seconds"] >= 172_000  # ~2 days

    names = {a.name for a in await alerts_module.evaluate(db, snapshot, clock)}
    assert {"sync_drift", "sync_pending_writes", "sync_conflicts_open"} <= names
    # A forged platform-owned column is reported as tampering, not as a normal edit.
    assert "policy_tampering_attempt" in names


async def test_bounce_spike_and_auth_failure_alerts(db, base, fernet, pepper, clock) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=FakeProvider(), fernet=fernet, clock=clock
    )
    for i in range(2):
        db.add(
            DeliveryEvent(
                outreach_id=ctx.outreach.id,
                kind="dsn_hard",
                provider="fake",
                external_key=f"dsn:{i}",
            )
        )
    db.add(
        ProviderConnection(
            user_id=base.user.id,
            provider="gmail",
            scopes=[],
            refresh_token_ref="gmail-refresh-token",
            status="expired",
        )
    )
    await db.commit()

    alerts = await alerts_module.evaluate(db, await _snapshot(db, clock), clock)
    by_name = {a.name: a for a in alerts}
    assert by_name["dsn_bounce_spike"].severity == "critical"
    assert by_name["provider_auth_failure"].severity == "critical"
    assert alerts[0].severity == "critical"  # most severe first


async def test_llm_budget_alerts_and_cost_metric(db, base, clock) -> None:
    db.add(
        AgentRun(
            request_id="run-cost-1",
            agent="drafting",
            entity_id=base.user.id,
            input_snapshot_hash="h",
            output={},
            output_schema_version="1",
            model_id="gemini-free",
            prompt_version="v1",
            tokens_in=100,
            tokens_out=50,
            cost_usd=Decimal("1.80"),
        )
    )
    await db.commit()

    snapshot = await _snapshot(db, clock, budget=2.0)
    assert snapshot.llm["spend_today_usd"] == pytest.approx(1.8)
    assert snapshot.llm["budget_used_ratio"] == pytest.approx(0.9)
    names = {a.name for a in await alerts_module.evaluate(db, snapshot, clock)}
    assert "llm_budget_high" in names and "llm_budget_breached" not in names

    db.add(
        AgentRun(
            request_id="run-cost-2",
            agent="drafting",
            entity_id=base.user.id,
            input_snapshot_hash="h",
            output={},
            output_schema_version="1",
            model_id="gemini-free",
            prompt_version="v1",
            cost_usd=Decimal("0.40"),
        )
    )
    await db.commit()
    breached = await alerts_module.evaluate(db, await _snapshot(db, clock, budget=2.0), clock)
    assert any(a.name == "llm_budget_breached" and a.severity == "critical" for a in breached)


async def test_dlq_and_halt_alerts(db, base, clock) -> None:
    job = Job(queue="send", payload={}, idempotency_key="dlq-src")
    db.add(job)
    await db.flush()
    db.add(
        DeadLetterItem(
            job_id=job.id,
            queue="send",
            attempts=5,
            error_class="GateError:suppressed",
            first_failed_at=clock.now(),
            last_failed_at=clock.now(),
            state="open",
        )
    )
    await safety.set_halt(
        db, scope="global", scope_id=None, reason="manual pause", set_by="user:owner"
    )
    await db.commit()

    snapshot = await _snapshot(db, clock)
    stats = {s.queue: s for s in snapshot.queues}
    assert stats["send"].dead == 1
    alerts = {a.name: a for a in await alerts_module.evaluate(db, snapshot, clock)}
    assert alerts["dlq_volume"].severity == "warning"
    assert alerts["sending_halted"].severity == "info"
    assert "manual pause" in alerts["sending_halted"].detail


async def test_volume_anomaly_uses_configured_cap(db, base, fernet, pepper, clock) -> None:
    """Caps are policy data, not constants (D15): the same volume is fine under one
    cap and an anomaly under a lower one; cap 0 disables the check."""
    from app.db.models import SendAttempt

    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=FakeProvider(), fernet=fernet, clock=clock
    )
    db.add(
        SendAttempt(
            outreach_id=ctx.outreach.id,
            stage="followup_1",
            idempotency_key=f"followup:{ctx.outreach.id}:1",
            result="accepted",
            gate_snapshot={},
        )
    )
    await db.commit()

    snapshot = await _snapshot(db, clock)
    disabled = await alerts_module.evaluate(db, snapshot, clock, daily_cap=0)
    assert all(a.name != "volume_anomaly" for a in disabled)

    generous = await alerts_module.evaluate(db, snapshot, clock, daily_cap=10)
    assert all(a.name != "volume_anomaly" for a in generous)

    tight = {a.name: a for a in await alerts_module.evaluate(db, snapshot, clock, daily_cap=1)}
    assert tight["volume_anomaly"].severity == "critical"
    assert tight["volume_anomaly"].value == 2.0


async def test_metrics_and_alerts_endpoints(db, base, fernet, pepper, clock, api) -> None:
    ctx = await advance_to_sendable(db, base, fernet, pepper, clock)
    await send_orchestrator.execute_send(
        db, outreach_id=ctx.outreach.id, provider=FakeProvider(), fernet=fernet, clock=clock
    )
    db.add(
        SuppressionEntry(
            email_hash="a" * 64,
            reason="unsubscribe",
            source="reply",
            created_by="system:inbound",
        )
    )
    await db.commit()

    resp = await api.get("/api/metrics")
    assert resp.status_code == 200
    body = resp.json()
    # Phase-4 keys still present (no breaking change), Phase-6 keys added.
    assert "qa_rejection_rate" in body and body["drafts_total"] >= 1
    assert body["funnel_sent"] == 1
    assert body["delivery_acceptance_rate"] == 1.0
    assert "queue_send_lag_seconds" in body
    assert "sync_conflicts_open" in body
    assert body["llm_daily_budget_usd"] >= 0
    assert body["quality_human_override_rate"] >= 0

    resp = await api.get("/api/alerts")
    assert resp.status_code == 200
    feed = resp.json()
    assert feed["count"] == len(feed["alerts"])
    assert all({"name", "severity", "detail"} <= set(a) for a in feed["alerts"])


async def test_ops_dashboard_renders(db, base, fernet, pepper, clock, api) -> None:
    await advance_to_sendable(db, base, fernet, pepper, clock)
    await db.commit()
    resp = await api.get("/ui/ops")
    assert resp.status_code == 200
    assert "Operations" in resp.text
    assert "Funnel" in resp.text and "Queues" in resp.text
    assert "Deliverability" in resp.text


async def test_ops_dashboard_shows_recovery_checklist(db, base, clock, api) -> None:
    from app.services import recovery_service

    run = await recovery_service.begin(
        db, source_archive="automail-test.sql.gz.enc", started_by="user:owner", clock=clock
    )
    await db.commit()

    resp = await api.get("/ui/ops")
    assert resp.status_code == 200
    assert "Restore recovery" in resp.text
    assert "global_halt" in resp.text
    assert "provider_sends_reconciled" in resp.text

    # Resume is refused before reconciliation (criterion 12) — the halt stays.
    resp = await api.post(f"/ui/ops/recovery/{run.id}/resume", data={"confirm": "RESUME"})
    assert resp.status_code == 303
    await db.refresh(run)
    assert run.state == "pending"
    assert await safety.halted_scopes(db, identity_id=base.identity.id, campaign_id=run.id) == [
        "global"
    ]

    # Reconcile → confirm → resume through the UI.
    assert (await api.post(f"/ui/ops/recovery/{run.id}/reconcile")).status_code == 303
    resp = await api.post(
        f"/ui/ops/recovery/{run.id}/confirm", data={"confirm": "CONFIRM", "notes": "drill"}
    )
    assert resp.status_code == 303
    await db.refresh(run)
    assert run.state == "reconciled"
    resp = await api.post(f"/ui/ops/recovery/{run.id}/resume", data={"confirm": "RESUME"})
    assert resp.status_code == 303
    await db.refresh(run)
    assert run.state == "resumed"
    assert await safety.halted_scopes(db, identity_id=base.identity.id, campaign_id=run.id) == []


async def test_global_resume_via_controls_is_blocked_during_recovery(db, base, clock, api) -> None:
    """The plain controls resume must not be a back door around criterion 12."""
    from app.db.models import AuditEvent
    from app.services import recovery_service

    await recovery_service.begin(db, source_archive="a.enc", started_by="user:owner", clock=clock)
    await db.commit()

    resp = await api.post(
        "/ui/controls/resume", data={"scope": "global", "scope_id": "", "confirm": "RESUME"}
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/ui/ops"
    assert await safety.halted_scopes(
        db, identity_id=base.identity.id, campaign_id=base.user.id
    ) == ["global"]
    refusal = await db.scalar(
        select(AuditEvent).where(AuditEvent.action == "safety.resume_refused")
    )
    assert refusal is not None
    assert refusal.detail["reason"] == "restore_reconciliation_incomplete"

"""Alert rules (ARCH §21). Pure evaluation over a metrics snapshot + a few direct
queries — no background daemon, no paging service, no cost.

Rules mirror the documented alert list: volume anomaly, DSN/bounce spike, auth
failure, repeated unknown outcomes, queue backlog, sync drift, policy tampering
(unresolved conflicts on platform-owned columns), LLM budget breach, suppression
processing failure, DLQ volume.

Alerts are advisory *signals for the operator*. The things that must stop sending
on their own are tripwires inside the send gate (ARCH §14/§20) — an alert never
substitutes for a halt, and an agent can never clear either.
"""

from dataclasses import dataclass
from datetime import UTC
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    DeadLetterItem,
    ProviderConnection,
    SafetyControl,
    SendAttempt,
    SyncConflict,
)
from app.observability.metrics import MetricsSnapshot

# Thresholds tuned for the tiny personal volumes in D15 — a "spike" at 10 sends/day
# is a couple of bounces, not a percentage of thousands.
BOUNCE_RATE_WARN = 0.10
BOUNCE_ABSOLUTE_WARN = 2
UNSUBSCRIBE_RATE_WARN = 0.20
UNKNOWN_OUTCOME_WARN = 2
QUEUE_LAG_WARN_SECONDS = 3600.0
SYNC_LAG_WARN_SECONDS = 86_400.0
DLQ_WARN = 1
BUDGET_WARN_RATIO = 0.8
VOLUME_ANOMALY_MULTIPLIER = 3.0

SEVERITIES = ("info", "warning", "critical")


@dataclass(frozen=True)
class Alert:
    name: str
    severity: str
    detail: str
    value: float = 0.0
    threshold: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "severity": self.severity,
            "detail": self.detail,
            "value": self.value,
            "threshold": self.threshold,
        }


async def evaluate(
    session: AsyncSession,
    snapshot: MetricsSnapshot,
    clock: Clock,
    *,
    daily_cap: int = 0,
) -> list[Alert]:
    """Return every firing alert, most severe first."""
    alerts: list[Alert] = []

    # --- deliverability: bounce spike (also a gate tripwire) ---
    bounce_rate = float(snapshot.delivery.get("bounce_rate", 0.0))
    hard_bounced = float(snapshot.delivery.get("hard_bounced", 0.0))
    if hard_bounced >= BOUNCE_ABSOLUTE_WARN and bounce_rate >= BOUNCE_RATE_WARN:
        alerts.append(
            Alert(
                "dsn_bounce_spike",
                "critical",
                f"{hard_bounced:.0f} hard bounces ({bounce_rate:.0%} of accepted sends)",
                bounce_rate,
                BOUNCE_RATE_WARN,
            )
        )

    unsub_rate = float(snapshot.delivery.get("unsubscribe_rate", 0.0))
    if unsub_rate >= UNSUBSCRIBE_RATE_WARN:
        alerts.append(
            Alert(
                "unsubscribe_rate_high",
                "warning",
                f"opt-out rate {unsub_rate:.0%} — review relevance and targeting",
                unsub_rate,
                UNSUBSCRIBE_RATE_WARN,
            )
        )

    # --- provider auth failure (identity halted by the tripwire) ---
    broken = (
        (
            await session.execute(
                select(ProviderConnection).where(ProviderConnection.status != "valid")
            )
        )
        .scalars()
        .all()
    )
    for connection in broken:
        alerts.append(
            Alert(
                "provider_auth_failure",
                "critical",
                f"{connection.provider} connection {connection.status} — re-auth required",
            )
        )

    # --- repeated unknown outcomes (ADR-007: reconcile, never blind-retry) ---
    unknown = float(snapshot.funnel.get("unknown_outcome", 0))
    if unknown >= UNKNOWN_OUTCOME_WARN:
        alerts.append(
            Alert(
                "unknown_outcomes_repeated",
                "critical",
                f"{unknown:.0f} sends with unresolved provider outcome — run reconcile",
                unknown,
                float(UNKNOWN_OUTCOME_WARN),
            )
        )

    # --- queue backlog + DLQ volume ---
    for stat in snapshot.queues:
        if stat.lag_seconds >= QUEUE_LAG_WARN_SECONDS:
            alerts.append(
                Alert(
                    "queue_backlog",
                    "warning",
                    f"queue '{stat.queue}' oldest ready job is {stat.lag_seconds / 3600:.1f}h old",
                    stat.lag_seconds,
                    QUEUE_LAG_WARN_SECONDS,
                )
            )
    dlq_open = int(
        await session.scalar(
            select(func.count()).select_from(DeadLetterItem).where(DeadLetterItem.state == "open")
        )
        or 0
    )
    if dlq_open >= DLQ_WARN:
        alerts.append(
            Alert(
                "dlq_volume",
                "warning",
                f"{dlq_open} dead-letter item(s) awaiting review",
                float(dlq_open),
                float(DLQ_WARN),
            )
        )

    # --- sync drift (sheet stale, pending writes, unresolved conflicts) ---
    sync_lag = float(snapshot.sync.get("lag_seconds", 0.0))
    if sync_lag >= SYNC_LAG_WARN_SECONDS:
        alerts.append(
            Alert(
                "sync_drift",
                "warning",
                f"sheet last synced {sync_lag / 3600:.1f}h ago",
                sync_lag,
                SYNC_LAG_WARN_SECONDS,
            )
        )
    if int(snapshot.sync.get("attempts_pending", 0)) > 0:
        alerts.append(
            Alert(
                "sync_pending_writes",
                "warning",
                f"{snapshot.sync['attempts_pending']} platform-owned write(s) pending — "
                "state is safe, the sheet is stale",
                float(snapshot.sync.get("attempts_pending", 0)),
            )
        )
    if int(snapshot.sync.get("conflicts_open", 0)) > 0:
        alerts.append(
            Alert(
                "sync_conflicts_open",
                "warning",
                f"{snapshot.sync['conflicts_open']} quarantined conflict(s) need resolution",
                float(snapshot.sync.get("conflicts_open", 0)),
            )
        )

    # --- policy tampering: sheet edits to platform-owned columns ---
    tampering = int(
        await session.scalar(
            select(func.count())
            .select_from(SyncConflict)
            .where(
                SyncConflict.resolution.is_(None),
                SyncConflict.field.notin_(["email", "row_presence", "platform_version"]),
            )
        )
        or 0
    )
    if tampering > 0:
        alerts.append(
            Alert(
                "policy_tampering_attempt",
                "warning",
                f"{tampering} sheet edit(s) to platform-owned columns were ignored and flagged",
                float(tampering),
            )
        )

    # --- LLM budget breach (ADR-018) ---
    budget_ratio = float(snapshot.llm.get("budget_used_ratio", 0.0))
    if budget_ratio >= 1.0:
        alerts.append(
            Alert(
                "llm_budget_breached",
                "critical",
                f"daily LLM budget exhausted (${snapshot.llm.get('spend_today_usd', 0):.4f}) — "
                "drafting falls back to deterministic",
                budget_ratio,
                1.0,
            )
        )
    elif budget_ratio >= BUDGET_WARN_RATIO:
        alerts.append(
            Alert(
                "llm_budget_high",
                "warning",
                f"{budget_ratio:.0%} of the daily LLM budget used",
                budget_ratio,
                BUDGET_WARN_RATIO,
            )
        )

    # --- volume anomaly: today's accepted sends vs the configured daily cap ---
    if daily_cap:
        day_start = clock.now().astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        today_accepted = int(
            await session.scalar(
                select(func.count())
                .select_from(SendAttempt)
                .where(
                    SendAttempt.result == "accepted",
                    SendAttempt.created_at >= day_start,
                )
            )
            or 0
        )
        if today_accepted > daily_cap:
            alerts.append(
                Alert(
                    "volume_anomaly",
                    "critical",
                    f"{today_accepted} sends today exceeds the configured cap {daily_cap}",
                    float(today_accepted),
                    float(daily_cap),
                )
            )

    # --- suppression processing failure: unsubscribe seen but no suppression row ---
    suppression_gap = int(snapshot.delivery.get("unsubscribes", 0)) < int(
        snapshot.funnel.get("do_not_contact", 0)
    )
    if suppression_gap:
        alerts.append(
            Alert(
                "suppression_processing_gap",
                "critical",
                "outreach marked DO_NOT_CONTACT without a matching suppression entry",
            )
        )

    # --- active halts are always surfaced (context for everything above) ---
    halts = (
        (await session.execute(select(SafetyControl).where(SafetyControl.halted.is_(True))))
        .scalars()
        .all()
    )
    for halt in halts:
        alerts.append(
            Alert(
                "sending_halted",
                "info",
                f"{halt.scope} halt active: {halt.reason} (set by {halt.set_by})",
            )
        )

    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(alerts, key=lambda a: (order.get(a.severity, 9), a.name))

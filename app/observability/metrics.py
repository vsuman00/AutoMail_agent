"""Operational metrics (ARCH §21). Read-only aggregates over existing tables — no
extra writes, no counters to drift.

Everything is derived on demand:
- **funnel**: imported → eligible → drafted → approved → sent → replied
- **queue**: depth, oldest-ready lag per queue, DLQ volume, unknown outcomes
- **sync**: document lag, pending/failed write attempts, open conflicts
- **delivery**: accept / bounce / reply / unsubscribe rates (never opens, D12)
- **llm**: today's spend vs budget, QA rejection + human override rates

Rates are computed over sends, so they stay meaningful at tiny volumes (D15).
"""

from dataclasses import dataclass, field
from datetime import UTC
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    AgentRun,
    Approval,
    Campaign,
    CampaignContact,
    Contact,
    DeadLetterItem,
    DeliveryEvent,
    InboundMessage,
    Job,
    MessageDraft,
    Outreach,
    SendAttempt,
    SpreadsheetDocument,
    SuppressionEntry,
    SyncAttempt,
    SyncConflict,
)
from app.domain.states import OutreachState

QUEUES = (
    "send",
    "followup",
    "inbound",
    "reconcile",
    "scheduler",
    "campaign_prepare",
    "draft_qa",
    "sheet_sync",
)


@dataclass
class QueueStat:
    queue: str
    queued: int = 0
    leased: int = 0
    dead: int = 0
    lag_seconds: float = 0.0  # age of the oldest job that is ready to run


@dataclass
class MetricsSnapshot:
    funnel: dict[str, int] = field(default_factory=dict)
    queues: list[QueueStat] = field(default_factory=list)
    sync: dict[str, Any] = field(default_factory=dict)
    delivery: dict[str, float] = field(default_factory=dict)
    llm: dict[str, float] = field(default_factory=dict)
    quality: dict[str, float] = field(default_factory=dict)

    def flat(self) -> dict[str, Any]:
        """Flat key/value form for `/api/metrics` (stable, scrape-friendly keys)."""
        out: dict[str, Any] = {}
        out.update({f"funnel_{k}": v for k, v in self.funnel.items()})
        for stat in self.queues:
            out[f"queue_{stat.queue}_queued"] = stat.queued
            out[f"queue_{stat.queue}_leased"] = stat.leased
            out[f"queue_{stat.queue}_dead"] = stat.dead
            out[f"queue_{stat.queue}_lag_seconds"] = round(stat.lag_seconds, 3)
        out.update({f"sync_{k}": v for k, v in self.sync.items()})
        out.update({f"delivery_{k}": v for k, v in self.delivery.items()})
        out.update({f"llm_{k}": v for k, v in self.llm.items()})
        out.update({f"quality_{k}": v for k, v in self.quality.items()})
        return out


async def _count(session: AsyncSession, model: Any, *where: Any) -> int:
    stmt = select(func.count()).select_from(model)
    if where:
        stmt = stmt.where(*where)
    return int(await session.scalar(stmt) or 0)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


async def funnel_counts(session: AsyncSession) -> dict[str, int]:
    """imported → eligible → drafted → approved → sent → replied (+ blocked paths)."""
    sent = await _count(session, SendAttempt, SendAttempt.result == "accepted")
    return {
        "imported": await _count(session, Contact),
        "suppressed": await _count(session, SuppressionEntry, SuppressionEntry.active.is_(True)),
        "campaign_members": await _count(session, CampaignContact),
        "eligible": await _count(
            session, CampaignContact, CampaignContact.eligibility == "eligible"
        ),
        "drafted": await _count(session, MessageDraft),
        "approved": await _count(session, Approval, Approval.decision == "approved"),
        "rejected": await _count(session, Approval, Approval.decision == "rejected"),
        "sent": sent,
        "bounced": await _count(session, Outreach, Outreach.state == OutreachState.BOUNCED),
        "replied": await _count(session, Outreach, Outreach.state == OutreachState.REPLIED),
        "do_not_contact": await _count(
            session, Outreach, Outreach.state == OutreachState.DO_NOT_CONTACT
        ),
        "unknown_outcome": await _count(
            session, Outreach, Outreach.state == OutreachState.PROVIDER_OUTCOME_UNKNOWN
        ),
        "campaigns_running": await _count(session, Campaign, Campaign.state == "RUNNING"),
    }


async def queue_stats(session: AsyncSession, clock: Clock) -> list[QueueStat]:
    """Depth + lag per queue. Lag is the age of the oldest *ready* job, which is
    what a backlog actually feels like (future-dated beats are not lag)."""
    now = clock.now()
    stats: list[QueueStat] = []
    rows = (
        await session.execute(
            select(Job.queue, Job.status, func.count(), func.min(Job.visible_at)).group_by(
                Job.queue, Job.status
            )
        )
    ).all()
    dead_rows: dict[str, int] = {
        str(queue): int(count)
        for queue, count in (
            await session.execute(
                select(DeadLetterItem.queue, func.count())
                .where(DeadLetterItem.state == "open")
                .group_by(DeadLetterItem.queue)
            )
        ).all()
    }
    by_queue: dict[str, QueueStat] = {}
    for queue, status, count, oldest_visible in rows:
        stat = by_queue.setdefault(queue, QueueStat(queue=queue))
        if status == "queued":
            stat.queued += int(count)
            if oldest_visible is not None and oldest_visible <= now:
                stat.lag_seconds = max(stat.lag_seconds, (now - oldest_visible).total_seconds())
        elif status == "leased":
            stat.leased += int(count)
    for queue, count in dead_rows.items():
        by_queue.setdefault(queue, QueueStat(queue=queue)).dead = int(count)
    for queue in QUEUES:
        stats.append(by_queue.pop(queue, QueueStat(queue=queue)))
    stats.extend(by_queue.values())  # any queue not in the known list
    return stats


async def sync_metrics(session: AsyncSession, clock: Clock) -> dict[str, Any]:
    """Sheet sync health: worst document lag, pending/failed writes, open conflicts."""
    now = clock.now()
    documents = (await session.execute(select(SpreadsheetDocument))).scalars().all()
    lag = 0.0
    never_synced = 0
    for document in documents:
        if document.last_sync_at is None:
            never_synced += 1
            continue
        lag = max(lag, (now - document.last_sync_at).total_seconds())
    return {
        "documents": len(documents),
        "documents_never_synced": never_synced,
        "documents_pending": sum(1 for d in documents if d.sync_state == "pending"),
        "documents_conflict": sum(1 for d in documents if d.sync_state == "conflict"),
        "lag_seconds": round(lag, 3),
        "attempts_pending": await _count(session, SyncAttempt, SyncAttempt.result == "pending"),
        "attempts_failed": await _count(session, SyncAttempt, SyncAttempt.result == "failed"),
        "conflicts_open": await _count(session, SyncConflict, SyncConflict.resolution.is_(None)),
    }


async def delivery_metrics(session: AsyncSession) -> dict[str, float]:
    """Rates that matter (D12): acceptance, bounce, reply, unsubscribe — no opens.
    Bounces come from parsed DSNs (`dsn_hard`/`dsn_soft`), never from guesses."""
    accepted = await _count(session, SendAttempt, SendAttempt.result == "accepted")
    attempts = await _count(session, SendAttempt)
    hard_bounced = await _count(session, DeliveryEvent, DeliveryEvent.kind == "dsn_hard")
    soft_bounced = await _count(session, DeliveryEvent, DeliveryEvent.kind == "dsn_soft")
    replies = await _count(session, InboundMessage, InboundMessage.classification == "reply")
    any_reply = await _count(session, Outreach, Outreach.state == OutreachState.REPLIED)
    unsubscribes = await _count(session, SuppressionEntry, SuppressionEntry.reason == "unsubscribe")
    quarantined = await _count(
        session,
        InboundMessage,
        InboundMessage.classification.in_(["ambiguous", "bounce_unmatched", "dsn_unmatched"]),
    )
    return {
        "attempts": float(attempts),
        "accepted": float(accepted),
        "acceptance_rate": _rate(accepted, attempts),
        "hard_bounced": float(hard_bounced),
        "soft_bounced": float(soft_bounced),
        "bounce_rate": _rate(hard_bounced, accepted),
        "replied": float(any_reply),
        "reply_rate": _rate(any_reply, accepted),
        "inbound_replies": float(replies),
        "inbound_quarantined": float(quarantined),
        "unsubscribes": float(unsubscribes),
        "unsubscribe_rate": _rate(unsubscribes, accepted),
    }


async def llm_metrics(
    session: AsyncSession, clock: Clock, *, daily_budget_usd: float
) -> dict[str, float]:
    """Today's spend against the budget breaker (ADR-018, DECISIONS O6). Uses the
    gateway's own accounting so the dashboard can never disagree with the breaker."""
    from app.agents.gateway import spent_today_usd

    day_start = clock.now().astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    spend_usd = float(await spent_today_usd(session, clock))
    runs_today = await _count(session, AgentRun, AgentRun.created_at >= day_start)
    return {
        "runs_total": float(await _count(session, AgentRun)),
        "runs_today": float(runs_today),
        "spend_today_usd": round(spend_usd, 6),
        "daily_budget_usd": float(daily_budget_usd),
        "budget_used_ratio": (
            _rate(int(spend_usd * 1_000_000), int(daily_budget_usd * 1_000_000))
            if daily_budget_usd
            else 0.0
        ),
    }


async def quality_metrics(session: AsyncSession) -> dict[str, float]:
    """Draft quality signals: QA rejection rate + human override rate (§21). The
    override rate — humans rejecting drafts at review — is the key AI-quality
    signal, so it is tracked separately from deterministic QA verdicts."""
    drafts = await _count(session, MessageDraft)
    qa_rejected = await _count(session, MessageDraft, MessageDraft.qa_status.startswith("rejected"))
    agent_drafts = await _count(session, MessageDraft, MessageDraft.origin == "agent")
    decisions = await _count(session, Approval)
    rejected = await _count(session, Approval, Approval.decision == "rejected")
    return {
        "drafts_total": float(drafts),
        "drafts_agent": float(agent_drafts),
        "drafts_deterministic": float(
            await _count(session, MessageDraft, MessageDraft.origin == "deterministic")
        ),
        "qa_rejection_rate": _rate(qa_rejected, drafts),
        "human_override_rate": _rate(rejected, decisions),
        "approval_decisions": float(decisions),
    }


async def snapshot(
    session: AsyncSession, clock: Clock, *, daily_budget_usd: float = 0.0
) -> MetricsSnapshot:
    return MetricsSnapshot(
        funnel=await funnel_counts(session),
        queues=await queue_stats(session, clock),
        sync=await sync_metrics(session, clock),
        delivery=await delivery_metrics(session),
        llm=await llm_metrics(session, clock, daily_budget_usd=daily_budget_usd),
        quality=await quality_metrics(session),
    )

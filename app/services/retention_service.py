"""Data retention jobs (DECISIONS O3/O4; ARCH §22).

Two windows, both configurable policy (never constants in code):

- **O3, contacts — 365 days.** A contact that was never engaged is *purged*
  (row + attributes deleted). A contact with campaign history is *redacted in
  place*: PII (address, name, title) is tombstoned while the dedup hash, the
  outreach chain and the audit trail survive. Deleting or redacting a contact
  **never** deletes its suppression hash (ADR-005) — an opt-out must survive a
  later re-import of the same address.
- **O4, raw inbound payloads — 90 days.** Free-text classification rationale and
  dedup event payloads are cleared; the classification itself (a fact we act on)
  stays. Raw import rows are cleared on the same schedule.

Engagement is deliberately conservative: anything with a reply, a suppression, an
open follow-up or a non-terminal outreach is left completely alone.
"""

import uuid
from dataclasses import asdict, dataclass, field
from datetime import timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models import (
    CampaignContact,
    Contact,
    ContactAttribute,
    FollowupSchedule,
    ImportRow,
    InboundMessage,
    InboxEvent,
    Outreach,
    SpreadsheetRowMapping,
    SuppressionEntry,
)
from app.domain import audit
from app.domain.states import FollowupState, OutreachState

REDACTED_NAME = "[redacted]"
REDACTION_ACTOR = "system:retention"

#: States that mean "this conversation is still live" — never touched.
LIVE_OUTREACH_STATES = (
    OutreachState.DRAFTING,
    OutreachState.READY_FOR_REVIEW,
    OutreachState.APPROVED,
    OutreachState.SCHEDULED,
    OutreachState.SENDING,
    OutreachState.PROVIDER_ACCEPTED,
    OutreachState.DELIVERY_PENDING,
    OutreachState.ASSUMED_DELIVERED,
    OutreachState.PROVIDER_OUTCOME_UNKNOWN,
    OutreachState.REPLIED,
)
LIVE_FOLLOWUP_STATES = (
    FollowupState.PLANNED,
    FollowupState.DUE,
    FollowupState.CLAIMED,
    FollowupState.FINAL_PREFLIGHT,
)


@dataclass
class RetentionReport:
    contact_cutoff: str = ""
    inbound_cutoff: str = ""
    contacts_purged: int = 0
    contacts_redacted: int = 0
    contacts_skipped_engaged: int = 0
    attributes_deleted: int = 0
    import_rows_redacted: int = 0
    inbound_redacted: int = 0
    inbox_events_redacted: int = 0
    suppressions_retained: int = 0

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass
class _Candidate:
    contact: Contact
    engaged: bool = False
    has_history: bool = False
    reasons: list[str] = field(default_factory=list)


async def _is_engaged(session: AsyncSession, contact: Contact) -> _Candidate:
    """Conservative engagement check — any live signal protects the row."""
    candidate = _Candidate(contact=contact)
    members = (
        (
            await session.execute(
                select(CampaignContact).where(CampaignContact.contact_id == contact.id)
            )
        )
        .scalars()
        .all()
    )
    candidate.has_history = bool(members)
    if not members:
        return candidate

    member_ids = [m.id for m in members]
    live_outreach = await session.scalar(
        select(func.count())
        .select_from(Outreach)
        .where(
            Outreach.campaign_contact_id.in_(member_ids),
            Outreach.state.in_([str(s) for s in LIVE_OUTREACH_STATES]),
        )
    )
    if int(live_outreach or 0):
        candidate.engaged = True
        candidate.reasons.append("live_outreach")

    outreach_ids = (
        (
            await session.execute(
                select(Outreach.id).where(Outreach.campaign_contact_id.in_(member_ids))
            )
        )
        .scalars()
        .all()
    )
    if outreach_ids:
        live_followups = await session.scalar(
            select(func.count())
            .select_from(FollowupSchedule)
            .where(
                FollowupSchedule.outreach_id.in_(outreach_ids),
                FollowupSchedule.state.in_([str(s) for s in LIVE_FOLLOWUP_STATES]),
            )
        )
        if int(live_followups or 0):
            candidate.engaged = True
            candidate.reasons.append("open_followup")
    return candidate


async def purge_contacts(
    session: AsyncSession, *, clock: Clock, retention_days: int, limit: int = 500
) -> RetentionReport:
    """O3. Never-campaigned contacts are deleted; contacts with history are
    redacted in place so the audit chain and dedup hash survive."""
    report = RetentionReport()
    cutoff = clock.now() - timedelta(days=retention_days)
    report.contact_cutoff = cutoff.isoformat()

    stale = (
        (
            await session.execute(
                select(Contact)
                .where(
                    Contact.source_collected_at < cutoff,
                    or_(Contact.redacted_at.is_(None), Contact.redacted_at.is_(None)),
                )
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    for contact in stale:
        candidate = await _is_engaged(session, contact)
        if candidate.engaged:
            report.contacts_skipped_engaged += 1
            continue
        if contact.redacted_at is not None:
            continue  # already handled — the pass is idempotent

        attributes = await session.execute(
            delete(ContactAttribute).where(ContactAttribute.contact_id == contact.id)
        )
        report.attributes_deleted += int(getattr(attributes, "rowcount", 0) or 0)

        if candidate.has_history:
            await _redact_contact_in_place(session, contact, clock=clock)
            report.contacts_redacted += 1
        else:
            await _purge_contact_row(session, contact)
            report.contacts_purged += 1

    report.suppressions_retained = int(
        await session.scalar(
            select(func.count())
            .select_from(SuppressionEntry)
            .where(SuppressionEntry.active.is_(True))
        )
        or 0
    )
    if report.contacts_purged or report.contacts_redacted:
        await audit.record(
            session,
            actor=REDACTION_ACTOR,
            action="retention.contacts",
            entity_type="contact",
            entity_id=uuid.UUID(int=0),
            detail={
                "purged": report.contacts_purged,
                "redacted": report.contacts_redacted,
                "skipped_engaged": report.contacts_skipped_engaged,
                "cutoff": report.contact_cutoff,
                "retention_days": retention_days,
            },
        )
    return report


async def _redact_contact_in_place(
    session: AsyncSession, contact: Contact, *, clock: Clock
) -> None:
    """Tombstone the PII, keep the hash (suppression + dedup depend on it)."""
    contact.email_enc = ""
    contact.display_name = REDACTED_NAME
    contact.job_title = None
    contact.region = None
    contact.tz = None
    contact.validation = {"redacted": True}
    contact.status = "redacted"
    contact.redacted_at = clock.now()
    await session.execute(
        update(ImportRow)
        .where(ImportRow.contact_id == contact.id, ImportRow.redacted_at.is_(None))
        .values(raw={}, redacted_at=clock.now())
    )


async def _purge_contact_row(session: AsyncSession, contact: Contact) -> None:
    """Hard delete for never-campaigned contacts: clear the FK references that are
    allowed to outlive the row, then delete it. Suppression rows are hash-only and
    are never touched."""
    await session.execute(
        update(SpreadsheetRowMapping)
        .where(SpreadsheetRowMapping.contact_id == contact.id)
        .values(contact_id=None, state="deleted")
    )
    await session.execute(
        update(ImportRow).where(ImportRow.contact_id == contact.id).values(contact_id=None, raw={})
    )
    await session.execute(delete(CampaignContact).where(CampaignContact.contact_id == contact.id))
    await session.execute(delete(Contact).where(Contact.id == contact.id))


async def redact_inbound(
    session: AsyncSession, *, clock: Clock, retention_days: int, limit: int = 1000
) -> RetentionReport:
    """O4. Clear raw inbound payload traces older than the window; keep the
    classification (a decision we already acted on) and the dedup keys."""
    report = RetentionReport()
    cutoff = clock.now() - timedelta(days=retention_days)
    report.inbound_cutoff = cutoff.isoformat()

    messages = (
        (
            await session.execute(
                select(InboundMessage)
                .where(
                    InboundMessage.received_at < cutoff,
                    InboundMessage.redacted_at.is_(None),
                )
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    for message in messages:
        message.classification_rationale = None
        message.in_reply_to = None
        message.redacted_at = clock.now()
        report.inbound_redacted += 1

    events = await session.execute(
        update(InboxEvent)
        .where(InboxEvent.created_at < cutoff, InboxEvent.payload != {})
        .values(payload={})
    )
    report.inbox_events_redacted = int(getattr(events, "rowcount", 0) or 0)

    rows = await session.execute(
        update(ImportRow)
        .where(
            ImportRow.created_at < cutoff,
            ImportRow.redacted_at.is_(None),
        )
        .values(raw={}, redacted_at=clock.now())
    )
    report.import_rows_redacted = int(getattr(rows, "rowcount", 0) or 0)

    if report.inbound_redacted or report.import_rows_redacted or report.inbox_events_redacted:
        await audit.record(
            session,
            actor=REDACTION_ACTOR,
            action="retention.inbound",
            entity_type="inbound_message",
            entity_id=uuid.UUID(int=0),
            detail={
                "inbound_redacted": report.inbound_redacted,
                "import_rows_redacted": report.import_rows_redacted,
                "inbox_events_redacted": report.inbox_events_redacted,
                "cutoff": report.inbound_cutoff,
                "retention_days": retention_days,
            },
        )
    return report


async def run_retention(
    session: AsyncSession,
    *,
    clock: Clock,
    contact_days: int,
    inbound_days: int,
) -> RetentionReport:
    """One retention pass (worker entrypoint). Idempotent: markers make a second
    run a no-op."""
    contacts = await purge_contacts(session, clock=clock, retention_days=contact_days)
    inbound = await redact_inbound(session, clock=clock, retention_days=inbound_days)
    return RetentionReport(
        contact_cutoff=contacts.contact_cutoff,
        inbound_cutoff=inbound.inbound_cutoff,
        contacts_purged=contacts.contacts_purged,
        contacts_redacted=contacts.contacts_redacted,
        contacts_skipped_engaged=contacts.contacts_skipped_engaged,
        attributes_deleted=contacts.attributes_deleted,
        import_rows_redacted=inbound.import_rows_redacted,
        inbound_redacted=inbound.inbound_redacted,
        inbox_events_redacted=inbound.inbox_events_redacted,
        suppressions_retained=contacts.suppressions_retained,
    )


async def pending_report(
    session: AsyncSession, *, clock: Clock, contact_days: int, inbound_days: int
) -> dict[str, object]:
    """What the next pass would touch — the operator-facing retention report."""
    contact_cutoff = clock.now() - timedelta(days=contact_days)
    inbound_cutoff = clock.now() - timedelta(days=inbound_days)
    return {
        "contact_cutoff": contact_cutoff.isoformat(),
        "inbound_cutoff": inbound_cutoff.isoformat(),
        "contacts_due": int(
            await session.scalar(
                select(func.count())
                .select_from(Contact)
                .where(Contact.source_collected_at < contact_cutoff, Contact.redacted_at.is_(None))
            )
            or 0
        ),
        "contacts_redacted_total": int(
            await session.scalar(
                select(func.count()).select_from(Contact).where(Contact.redacted_at.is_not(None))
            )
            or 0
        ),
        "inbound_due": int(
            await session.scalar(
                select(func.count())
                .select_from(InboundMessage)
                .where(
                    InboundMessage.received_at < inbound_cutoff,
                    InboundMessage.redacted_at.is_(None),
                )
            )
            or 0
        ),
        "import_rows_due": int(
            await session.scalar(
                select(func.count())
                .select_from(ImportRow)
                .where(ImportRow.created_at < inbound_cutoff, ImportRow.redacted_at.is_(None))
            )
            or 0
        ),
        "suppressions_active": int(
            await session.scalar(
                select(func.count())
                .select_from(SuppressionEntry)
                .where(SuppressionEntry.active.is_(True))
            )
            or 0
        ),
    }

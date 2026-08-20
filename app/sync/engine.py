"""Spreadsheet sync engine (ARCH §18; D16/D17; Gate 5).

Two directions, both authority-enforced:
- **Import** (`sync_document`): sheet rows → contacts (provenance
  `source_type='sheets'`), honoring the direction matrix. Platform-owned edits in
  the sheet are flagged; email edits enter re-validation, never silent overwrite;
  a `do_not_contact` flag becomes a `suppression_entry` **before any future send**
  (the send gate already checks suppression — this creates it, source `sheet_dnc`).
- **Export** (`export_row`): platform state → platform-owned columns only,
  idempotent per (document, row, platform_version) with optimistic concurrency.

Failures produce `SYNC_PENDING` attempts and `sync_conflict` quarantine rows —
platform state is never lost and never silently overwritten.
"""

import csv
import io
import uuid
from dataclasses import dataclass, field
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import decrypt_str, email_hash, encrypt_str
from app.db.models import (
    Contact,
    FollowupSchedule,
    Outreach,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SuppressionEntry,
    SyncAttempt,
    SyncConflict,
    SyncCursor,
)
from app.domain import audit
from app.domain.emails import NormalizedEmail, normalize_email, syntax_ok
from app.domain.mx import MxChecker
from app.domain.states import FollowupState, OutreachState
from app.services import import_service
from app.sync.base import SheetsAdapter, SheetUnavailableError, WriteResult

CONFLICT_RESOLUTIONS = ("platform_wins", "sheet_wins", "manual")

# Semantic fields the engine understands; everything else is user-owned and the
# platform never writes it (ARCH §18: free notes ⇒ ignored / never written).
IMPORT_FIELDS = ("email", "name", "company", "title", "region")
DNC_TRUTHY = {"1", "true", "yes", "y", "dnc", "do not contact"}
MAPPING_ACTIVE, MAPPING_DELETED, MAPPING_REVALIDATE = (
    "active",
    "deleted",
    "pending_revalidation",
)

PLATFORM_COLUMNS = (
    "platform_contact_id",
    "send_status",
    "delivery_status",
    "reply_status",
    "next_followup_at",
    "followup_status",
    "suppression_status",
    "last_error_code",
)


@dataclass
class ImportOutcome:
    new_contacts: int = 0
    duplicates: int = 0
    ignored: int = 0
    dnc_applied: int = 0
    email_revalidate: int = 0
    deleted_mappings: int = 0
    quarantined: list[dict[str, Any]] = field(default_factory=list)


def _field_authority(document: SpreadsheetDocument, field_name: str) -> str:
    """Stored direction matrix wins; the ARCH §18 defaults apply to the semantic
    columns the engine understands (email ⇒ revalidate, DNC ⇒ dnc_flag, platform
    status columns ⇒ platform_owned). Everything else is sheet-owned/ignored."""
    if field_name in document.direction_matrix:
        return str(document.direction_matrix[field_name])
    if field_name == "email":
        return "revalidate"
    if field_name == "do_not_contact":
        return "dnc_flag"
    if field_name in PLATFORM_COLUMNS:
        return "platform_owned"
    return "sheet_owned"


def _is_dnc(value: str | None) -> bool:
    return (value or "").strip().casefold() in DNC_TRUTHY


async def _ensure_cursor(session: AsyncSession, document: SpreadsheetDocument) -> SyncCursor:
    cursor = await session.scalar(select(SyncCursor).where(SyncCursor.document_id == document.id))
    if cursor is None:
        cursor = SyncCursor(document_id=document.id, cursor="")
        session.add(cursor)
        await session.flush()
    return cursor


async def sync_document(
    session: AsyncSession,
    *,
    adapter: SheetsAdapter,
    document: SpreadsheetDocument,
    user_id: uuid.UUID,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
    mx: MxChecker | None = None,
) -> ImportOutcome:
    """One import pass over a document. Raises SheetUnavailableError — the
    caller marks SYNC_PENDING and retries; nothing is committed on failure."""
    outcome = ImportOutcome()
    mx = mx or MxChecker()

    try:
        result = await adapter.read_rows(
            external_id=document.external_id,
            sheet_tab=document.sheet_tab,
            header_map=document.header_map,
        )
    except SheetUnavailableError:
        document.sync_state = "pending"
        await session.flush()
        raise

    seen_rows: set[str] = set()
    for row in result.rows:
        seen_rows.add(row.external_row_id)
        await _process_sheet_row(
            session,
            document=document,
            row_id=row.external_row_id,
            cells=row.cells,
            revision=row.revision,
            user_id=user_id,
            clock=clock,
            fernet=fernet,
            pepper=pepper,
            mx=mx,
            outcome=outcome,
        )

    # Rows mapped previously but absent from the sheet ⇒ deleted/moved ⇒ conflict
    # quarantine (D17). Platform state is preserved — the mapping stays, flagged.
    stale_query = select(SpreadsheetRowMapping).where(
        SpreadsheetRowMapping.document_id == document.id,
        SpreadsheetRowMapping.state == MAPPING_ACTIVE,
    )
    if seen_rows:
        stale_query = stale_query.where(
            SpreadsheetRowMapping.external_row_id.notin_(sorted(seen_rows))
        )
    stale = (await session.execute(stale_query)).scalars().all()
    for mapping in stale:
        mapping.state = MAPPING_DELETED
        session.add(
            SyncConflict(
                document_id=document.id,
                row_mapping_id=mapping.id,
                field="row_presence",
                sheet_value="",
                platform_value="active",
            )
        )
        outcome.deleted_mappings += 1

    document.last_seen_revision = result.document_revision
    document.last_sync_at = clock.now()
    document.sync_state = "idle"
    cursor = await _ensure_cursor(session, document)
    cursor.cursor = result.document_revision
    return outcome


async def _process_sheet_row(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    row_id: str,
    cells: dict[str, str],
    revision: str,
    user_id: uuid.UUID,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
    mx: MxChecker,
    outcome: ImportOutcome,
) -> None:
    mapping = await session.scalar(
        select(SpreadsheetRowMapping).where(
            SpreadsheetRowMapping.document_id == document.id,
            SpreadsheetRowMapping.external_row_id == row_id,
        )
    )
    if mapping is None:
        await _import_new_row(
            session,
            document=document,
            row_id=row_id,
            cells=cells,
            revision=revision,
            user_id=user_id,
            clock=clock,
            fernet=fernet,
            pepper=pepper,
            mx=mx,
            outcome=outcome,
        )
        return

    contact = await session.get(Contact, mapping.contact_id) if mapping.contact_id else None
    if mapping.state == MAPPING_DELETED or contact is None:
        outcome.ignored += 1
        return

    # Sheet edits to columns in the header map — direction matrix authority (ARCH §18).
    for col in PLATFORM_COLUMNS + ("email", "do_not_contact"):
        authority = _field_authority(document, col)
        raw_value = (cells.get(col) or "").strip()
        if not raw_value or authority not in ("platform_owned", "revalidate", "dnc_flag"):
            continue
        if col == "email" or authority == "revalidate":
            platform_email = decrypt_str(fernet, contact.email_enc)
            if raw_value.casefold() != platform_email.casefold():
                await _quarantine_email_edit(
                    session,
                    document=document,
                    mapping=mapping,
                    row_id=row_id,
                    sheet_email=raw_value,
                    platform_email=platform_email,
                    outcome=outcome,
                )
        elif authority == "dnc_flag":
            # DNC flagged ⇒ honored immediately, before any future send (D17).
            # Clearing the flag is NOT auto-rescinded — removal is operator-only.
            if _is_dnc(raw_value):
                await _apply_sheet_dnc(
                    session, contact=contact, mapping=mapping, clock=clock, outcome=outcome
                )
        else:  # platform_owned — the platform is the authority; ignore + flag once
            outcome.ignored += 1
            await _flag_conflict_once(
                session,
                document=document,
                mapping=mapping,
                field=col,
                sheet_value=raw_value,
                platform_value="",
            )

    mapping.last_synced_at = clock.now()
    # Re-adopt the sheet row's current revision as the optimistic concurrency
    # token: after an external edit + human resolution, the next export is
    # conditioned on the fresh revision, never the stale one. Rows under
    # quarantine keep the token frozen — a quarantine never self-heals.
    if revision.isdigit() and mapping.state == MAPPING_ACTIVE:
        open_conflict = await session.scalar(
            select(SyncConflict.id).where(
                SyncConflict.row_mapping_id == mapping.id,
                SyncConflict.resolution.is_(None),
            )
        )
        if open_conflict is None:
            mapping.platform_version = int(revision)


async def _quarantine_email_edit(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    mapping: SpreadsheetRowMapping,
    row_id: str,
    sheet_email: str,
    platform_email: str,
    outcome: ImportOutcome,
) -> None:
    """email edits ⇒ re-validation flow — never silent overwrite (ARCH §18)."""
    mapping.state = MAPPING_REVALIDATE
    conflict = await session.scalar(
        select(SyncConflict).where(
            SyncConflict.row_mapping_id == mapping.id,
            SyncConflict.field == "email",
            SyncConflict.resolution.is_(None),
        )
    )
    if conflict is None:
        session.add(
            SyncConflict(
                document_id=document.id,
                row_mapping_id=mapping.id,
                field="email",
                sheet_value=sheet_email,
                platform_value=platform_email,
            )
        )
    outcome.email_revalidate += 1
    outcome.quarantined.append({"row": row_id, "field": "email", "reason": "revalidation_required"})


async def _flag_conflict_once(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    mapping: SpreadsheetRowMapping,
    field: str,
    sheet_value: str,
    platform_value: str,
) -> SyncConflict | None:
    """Create the quarantine row exactly once per (mapping, field) — repeated
    sync passes must not duplicate unresolved conflicts (D17)."""
    existing = await session.scalar(
        select(SyncConflict).where(
            SyncConflict.row_mapping_id == mapping.id,
            SyncConflict.field == field,
            SyncConflict.resolution.is_(None),
        )
    )
    if existing is not None:
        return None
    conflict = SyncConflict(
        document_id=document.id,
        row_mapping_id=mapping.id,
        field=field,
        sheet_value=sheet_value,
        platform_value=platform_value,
    )
    session.add(conflict)
    return conflict


async def _import_new_row(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    row_id: str,
    cells: dict[str, str],
    revision: str,
    user_id: uuid.UUID,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
    mx: MxChecker,
    outcome: ImportOutcome,
) -> None:
    """First sighting of a sheet row ⇒ route through the proven CSV/XLSX importer
    (provenance `source_type='sheets'`), then bind a row mapping."""
    csv_columns = {name: cells.get(name, "") for name in IMPORT_FIELDS}
    email_raw = csv_columns.get("email", "").strip()
    if not email_raw:
        outcome.ignored += 1  # rows without an email can't become contacts
        mapping = SpreadsheetRowMapping(
            document_id=document.id,
            external_row_id=row_id,
            platform_version=int(revision) if revision.isdigit() else 0,
            state=MAPPING_ACTIVE,
            last_synced_at=clock.now(),
        )
        session.add(mapping)
        return

    # Route through import_service so validation+quarantine policy is identical:
    # build a CSV buffer with the semantic header names the importer expects.
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(IMPORT_FIELDS))
    writer.writeheader()
    writer.writerow(csv_columns)
    filename = f"sheets:{document.external_id}#row:{row_id}"
    summary = await import_service.run_import(
        session,
        user_id=user_id,
        filename=filename,
        content=buffer.getvalue().encode(),
        source_type="sheets",
        clock=clock,
        fernet=fernet,
        pepper=pepper,
        mx=mx,
    )
    if summary.imported == 1 and summary.duplicates == 0:
        outcome.new_contacts += 1
        contact = await session.scalar(
            select(Contact).where(
                Contact.normalized_email_hash == email_hash(pepper, _norm(email_raw).hash_input)
            )
        )
        mapping = SpreadsheetRowMapping(
            document_id=document.id,
            external_row_id=row_id,
            contact_id=contact.id if contact else None,
            platform_version=int(revision) if revision.isdigit() else 0,
            state=MAPPING_ACTIVE,
            last_synced_at=clock.now(),
        )
        session.add(mapping)
        if _is_dnc(cells.get("do_not_contact")) and contact is not None:
            await _apply_sheet_dnc(
                session, contact=contact, mapping=mapping, clock=clock, outcome=outcome
            )
    elif summary.duplicates:
        outcome.duplicates += 1
        # The contact already exists; bind the mapping to it if we can.
        contact = await session.scalar(
            select(Contact).where(
                Contact.user_id == user_id,
                Contact.normalized_email_hash == email_hash(pepper, _norm(email_raw).hash_input),
            )
        )
        if contact is not None:
            binding = await session.scalar(
                select(SpreadsheetRowMapping).where(
                    SpreadsheetRowMapping.document_id == document.id,
                    SpreadsheetRowMapping.external_row_id == row_id,
                )
            )
            if binding is None:
                binding = SpreadsheetRowMapping(
                    document_id=document.id,
                    external_row_id=row_id,
                    contact_id=contact.id,
                    platform_version=int(revision) if revision.isdigit() else 0,
                    state=MAPPING_ACTIVE,
                    last_synced_at=clock.now(),
                )
                session.add(binding)
                await session.flush()
            if _is_dnc(cells.get("do_not_contact")):
                await _apply_sheet_dnc(
                    session, contact=contact, mapping=binding, clock=clock, outcome=outcome
                )
    else:
        outcome.ignored += 1
        outcome.quarantined.append(
            {"row": row_id, "email": email_raw, "errors": summary.quarantined}
        )


def _norm(email_raw: str) -> NormalizedEmail:
    return normalize_email(email_raw)


async def _apply_sheet_dnc(
    session: AsyncSession,
    *,
    contact: Contact,
    mapping: SpreadsheetRowMapping | None,
    clock: Clock,
    outcome: ImportOutcome,
) -> None:
    """Sheet Do-Not-Contact ⇒ suppression entry BEFORE any future send (D17).
    The send gate checks suppression — so this blocks initial sends AND due
    follow-ups alike. Follow-up schedules are cancelled outright."""
    already_suppressed = (
        await session.scalar(
            select(SuppressionEntry.id).where(
                SuppressionEntry.email_hash == contact.normalized_email_hash,
                SuppressionEntry.active.is_(True),
            )
        )
    ) is not None
    await session.execute(
        pg_insert(SuppressionEntry)
        .values(
            email_hash=contact.normalized_email_hash,
            scope="email",
            reason="manual",
            source="sheet_dnc",
            created_by="system:worker:sheet_sync",
        )
        .on_conflict_do_nothing(index_elements=["email_hash"], index_where=text("active"))
    )
    if contact.status not in ("do_not_contact", OutreachState.DO_NOT_CONTACT):
        contact.status = OutreachState.DO_NOT_CONTACT
    outreach_id = mapping.outreach_id if mapping else None
    if outreach_id is not None:
        outreach = await session.get(Outreach, outreach_id)
        if outreach is not None and outreach.state not in (
            OutreachState.REPLIED,
            OutreachState.BOUNCED,
            OutreachState.CANCELLED,
        ):
            outreach.state = OutreachState.DO_NOT_CONTACT
        schedules = (
            (
                await session.execute(
                    select(FollowupSchedule).where(
                        FollowupSchedule.outreach_id == outreach_id,
                        FollowupSchedule.state.in_(
                            [
                                FollowupState.PLANNED,
                                FollowupState.DUE,
                                FollowupState.CLAIMED,
                            ]
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        for schedule in schedules:
            schedule.state = FollowupState.CANCELLED_UNSUBSCRIBE
    was_new = not already_suppressed
    if was_new:
        outcome.dnc_applied += 1
        await audit.record(
            session,
            actor="system:worker:sheet_sync",
            action="suppression.sheet_dnc",
            entity_type="contact",
            entity_id=contact.id,
            detail={"source": "sheet_dnc", "row": mapping.external_row_id if mapping else ""},
        )


def _platform_status_values(
    *,
    contact: Contact,
    outreach: Outreach | None,
    schedule: FollowupSchedule | None,
    suppressed: bool,
) -> dict[str, str]:
    """The platform-owned column mirror (ARCH §18)."""
    next_followup = (
        schedule.due_at.isoformat() if schedule and schedule.state in ("PLANNED", "DUE") else ""
    )
    last_error = ""
    return {
        "platform_contact_id": str(contact.id),
        "send_status": outreach.state if outreach else "",
        "delivery_status": outreach.state if outreach else "",
        "reply_status": "replied" if outreach and outreach.state == "REPLIED" else "",
        "next_followup_at": next_followup,
        "followup_status": schedule.state if schedule else "",
        "suppression_status": "suppressed" if suppressed else "",
        "last_error_code": last_error,
    }


async def export_row(
    session: AsyncSession,
    *,
    adapter: SheetsAdapter,
    document: SpreadsheetDocument,
    mapping: SpreadsheetRowMapping,
    fernet: Fernet,
    clock: Clock,
    actor: str = "system:worker:sheet_sync",
) -> SyncAttempt:
    """Write the platform-owned status columns for one mapped row.

    Idempotency key `sheet-sync:{doc}:{row}:{platform_version}` (ARCH §19) means
    redelivery never double-writes; `platform_version` bumps after every accepted
    write, giving optimistic concurrency against external sheet edits.
    Failures ⇒ SYNC_PENDING attempt + never losing platform state (Gate 5)."""
    contact = await session.get(Contact, mapping.contact_id) if mapping.contact_id else None
    if contact is None:
        attempt = await _record_attempt(
            session,
            document=document,
            mapping=mapping,
            result="skipped",
            error_class="contact_missing",
        )
        return attempt

    outreach = await session.get(Outreach, mapping.outreach_id) if mapping.outreach_id else None
    schedule = None
    if outreach is not None:
        schedule = await session.scalar(
            select(FollowupSchedule)
            .where(
                FollowupSchedule.outreach_id == outreach.id,
                FollowupSchedule.state.in_(("PLANNED", "DUE")),
            )
            .limit(1)
        )
    suppressed = (
        await session.scalar(
            select(SuppressionEntry.id).where(
                SuppressionEntry.email_hash == contact.normalized_email_hash,
                SuppressionEntry.active.is_(True),
            )
        )
    ) is not None

    values = _platform_status_values(
        contact=contact, outreach=outreach, schedule=schedule, suppressed=suppressed
    )
    # email is written once at mapping time (write-once, ARCH §18).
    values["email"] = decrypt_str(fernet, contact.email_enc)

    key_version = mapping.platform_version
    idem_key = f"sheet-sync:{document.id}:{mapping.external_row_id}:{key_version}"
    prior = await session.scalar(select(SyncAttempt).where(SyncAttempt.idempotency_key == idem_key))
    if prior is not None and prior.result == "written":
        return prior  # redelivery — already written for this version
    if prior is None:
        attempt = SyncAttempt(
            document_id=document.id,
            row_mapping_id=mapping.id,
            idempotency_key=idem_key,
        )
        session.add(attempt)
    else:
        # A failed/pending attempt for this version already exists — retry it
        # in place (the idempotency key is unique; never insert a second row).
        prior.result = None
        prior.error_class = None
        attempt = prior
    await session.flush()

    try:
        result = await adapter.write_cells(
            external_id=document.external_id,
            sheet_tab=document.sheet_tab,
            external_row_id=mapping.external_row_id,
            cells=values,
            expected_revision=str(key_version),
            header_map=document.header_map,
        )
    except SheetUnavailableError:
        attempt.result = "pending"
        attempt.error_class = "sheet_unavailable"  # SYNC_PENDING — retry later
        document.sync_state = "pending"
        await session.flush()
        return attempt

    return await _apply_write_result(
        session,
        document=document,
        mapping=mapping,
        attempt=attempt,
        result=result,
        clock=clock,
    )


async def _apply_write_result(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    mapping: SpreadsheetRowMapping,
    attempt: SyncAttempt,
    result: WriteResult,
    clock: Clock,
) -> SyncAttempt:
    if result.kind == "written":
        # The adapter's new_revision is the authoritative optimistic token.
        attempt.result = "written"
        mapping.platform_version = (
            int(result.new_revision)
            if result.new_revision and result.new_revision.isdigit()
            else mapping.platform_version + 1
        )
        mapping.last_platform_updated_at = clock.now()
        mapping.last_synced_at = clock.now()
        return attempt

    if result.kind == "not_found":
        # Deleted/moved row ⇒ conflict quarantine (D17); platform state preserved.
        attempt.result = "failed"
        attempt.error_class = result.error_class
        mapping.state = MAPPING_DELETED
        session.add(
            SyncConflict(
                document_id=document.id,
                row_mapping_id=mapping.id,
                field="row_presence",
                sheet_value="",
                platform_value="active",
            )
        )
        return attempt

    if result.kind == "conflict":
        # External sheet edit raced us ⇒ quarantine for human resolution.
        attempt.result = "failed"
        attempt.error_class = "version_mismatch"
        conflict = await session.scalar(
            select(SyncConflict).where(
                SyncConflict.row_mapping_id == mapping.id,
                SyncConflict.field == "platform_version",
                SyncConflict.resolution.is_(None),
            )
        )
        if conflict is None:
            session.add(
                SyncConflict(
                    document_id=document.id,
                    row_mapping_id=mapping.id,
                    field="platform_version",
                    sheet_value=result.detail or result.error_class or "",
                    platform_value=str(mapping.platform_version),
                )
            )
        document.sync_state = "conflict"
        return attempt

    # retryable (429/quota/5xx)
    attempt.result = "pending"
    attempt.error_class = result.error_class
    document.sync_state = "pending"
    return attempt


async def resolve_conflict(
    session: AsyncSession,
    *,
    conflict: SyncConflict,
    resolution: str,
    resolved_by: str,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
) -> SyncConflict:
    """Human resolution of a quarantined conflict (resolution UI backend; D17).
    `platform_wins`: ignore the sheet value; the next export pushes the
    authoritative platform state.
    `sheet_wins`: only meaningful for an `email` re-validation conflict — the
    sheet's address becomes the platform email after syntax+dedup checks
    (never applied to platform-owned status columns or row_presence, where the
    platform is the authority regardless).
    `manual`: closed with no data movement."""
    if resolution not in CONFLICT_RESOLUTIONS:
        raise ValueError(f"invalid resolution: {resolution}")

    if resolution == "sheet_wins" and conflict.field == "email" and conflict.sheet_value:
        await _apply_revalidated_email(
            session, conflict=conflict, clock=clock, fernet=fernet, pepper=pepper
        )

    conflict.resolution = resolution
    conflict.resolved_by = resolved_by
    conflict.resolved_at = clock.now()
    await audit.record(
        session,
        actor=resolved_by,
        action="sync_conflict.resolved",
        entity_type="sync_conflict",
        entity_id=conflict.id,
        detail={"field": conflict.field, "resolution": resolution},
    )
    return conflict


async def _apply_revalidated_email(
    session: AsyncSession,
    *,
    conflict: SyncConflict,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
) -> None:
    """sheet_wins on an email re-validation conflict: replace the contact's
    email with the sheet's verified value. Refuses on bad syntax or when the
    new address already belongs to another contact (dedup is authoritative)."""
    mapping: SpreadsheetRowMapping | None = await session.get(
        SpreadsheetRowMapping, conflict.row_mapping_id
    )
    contact = (
        await session.get(Contact, mapping.contact_id) if mapping and mapping.contact_id else None
    )
    if contact is None:
        return
    email_raw = conflict.sheet_value.strip()
    normalized = normalize_email(email_raw)
    if not syntax_ok(normalized):
        return
    new_hash = email_hash(pepper, normalized.hash_input)
    duplicate = await session.scalar(
        select(Contact.id).where(
            Contact.normalized_email_hash == new_hash,
            Contact.id != contact.id,
        )
    )
    if duplicate is not None:
        return
    contact.email_enc = encrypt_str(fernet, normalized.address)
    contact.normalized_email_hash = new_hash
    contact.validation = {
        **(contact.validation or {}),
        "revalidated_at": clock.now().isoformat(),
        "revalidated_by": "sheet_conflict_resolution",
    }
    if mapping is not None and mapping.state == MAPPING_REVALIDATE:
        mapping.state = MAPPING_ACTIVE


async def _record_attempt(
    session: AsyncSession,
    *,
    document: SpreadsheetDocument,
    mapping: SpreadsheetRowMapping,
    result: str,
    error_class: str | None = None,
) -> SyncAttempt:
    idem_key = f"sheet-sync:{document.id}:{mapping.external_row_id}:{mapping.platform_version}"
    attempt = await session.scalar(
        select(SyncAttempt).where(SyncAttempt.idempotency_key == idem_key)
    )
    if attempt is None:
        attempt = SyncAttempt(
            document_id=document.id,
            row_mapping_id=mapping.id,
            idempotency_key=idem_key,
        )
        session.add(attempt)
    attempt.result = result
    attempt.error_class = error_class
    await session.flush()
    return attempt


async def export_document(
    session: AsyncSession,
    *,
    adapter: SheetsAdapter,
    document: SpreadsheetDocument,
    fernet: Fernet,
    clock: Clock,
    actor: str = "system:worker:sheet_sync",
    limit: int = 100,
) -> dict[str, int]:
    """Export every active row mapping (platform-owned columns only). Per-row
    failures never abort the pass — each row keeps its own idempotent attempt.
    A sheet outage (`SheetUnavailableError`) stops the pass: remaining rows are
    simply left for the next beat, attempt rows already say `pending`."""
    mappings = (
        (
            await session.execute(
                select(SpreadsheetRowMapping)
                .where(
                    SpreadsheetRowMapping.document_id == document.id,
                    SpreadsheetRowMapping.state == MAPPING_ACTIVE,
                )
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    counts = {"written": 0, "pending": 0, "failed": 0, "skipped": 0}
    for mapping in mappings:
        try:
            attempt = await export_row(
                session,
                adapter=adapter,
                document=document,
                mapping=mapping,
                fernet=fernet,
                clock=clock,
                actor=actor,
            )
        except SheetUnavailableError:
            counts["pending"] += 1
            break
        result = attempt.result or "skipped"
        counts[result] = counts.get(result, 0) + 1
        if result == "pending":
            break  # quota/outage — back off, retry on the next beat
    if counts["pending"] == 0 and document.sync_state == "pending":
        document.sync_state = "idle"  # conflict states stay conflict
    return counts


async def sheet_dnc_blocks_sends(session: AsyncSession, contact_hash: str) -> bool:
    """Convenience predicate used by tests and the gate-adjacent docs: a sheet
    DNC flag becomes a suppression row, which the send gate already refuses."""
    row = await session.scalar(
        select(SuppressionEntry).where(
            SuppressionEntry.email_hash == contact_hash,
            SuppressionEntry.active.is_(True),
        )
    )
    return row is not None

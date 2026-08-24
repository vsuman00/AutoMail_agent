"""CSV/XLSX import: parse, validate, dedup, quarantine (ARCH §12 steps 1–2).

Malformed rows are quarantined into import_row with reasons — never silently
dropped. Every original column is preserved as an encrypted contact_attribute.
"""

import csv
import io
import uuid
from dataclasses import dataclass, field
from typing import Any

from cryptography.fernet import Fernet
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.core.crypto import email_hash, encrypt_str
from app.core.uploads import UploadRejected
from app.db.models import (
    Company,
    Contact,
    ContactAttribute,
    ImportBatch,
    ImportRow,
    SuppressionEntry,
)
from app.domain import audit
from app.domain.disposable import is_disposable
from app.domain.emails import EmailNormalizationError, NormalizedEmail, normalize_email, syntax_ok
from app.domain.mx import MxChecker

HEADER_ALIASES: dict[str, set[str]] = {
    "email": {"email", "e-mail", "mail", "email address", "work email"},
    "name": {"name", "full name", "contact name", "recruiter", "recruiter name"},
    "company": {"company", "company name", "employer", "org", "organization"},
    "title": {"title", "job title", "role", "position"},
    "region": {"region", "country", "country code", "location"},
}


@dataclass
class ImportSummary:
    batch_id: uuid.UUID
    total: int = 0
    imported: int = 0
    duplicates: int = 0
    quarantined: list[dict[str, Any]] = field(default_factory=list)


def map_headers(fieldnames: list[str]) -> dict[str, str]:
    lowered = {h.strip().casefold(): h for h in fieldnames if h and h.strip()}
    mapping: dict[str, str] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for alias in aliases:
            if alias in lowered:
                mapping[canonical] = lowered[alias]
                break
    return mapping


def parse_csv(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8-sig")
    return [dict(row) for row in csv.DictReader(text.splitlines()) if row]


def parse_xlsx(content: bytes) -> list[dict[str, str]]:
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        return []
    headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [
        {headers[i]: ("" if v is None else str(v)) for i, v in enumerate(row) if headers[i]}
        for row in rows[1:]
        if any(v is not None for v in row)
    ]


async def run_rows_import(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    rows: list[dict[str, str]],
    source_type: str,
    source_reference: str,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
    mx: MxChecker | None = None,
    max_rows: int | None = None,
) -> ImportSummary:
    """Route manual and paste-grid rows through the file importer unchanged."""
    if not rows:
        raise UploadRejected("empty_input")
    if max_rows is not None and len(rows) > max_rows:
        raise UploadRejected("too_many_rows", f"{len(rows)} > {max_rows}")
    fieldnames = list(dict.fromkeys(key.strip() for row in rows for key in row if key.strip()))
    if not fieldnames or len(fieldnames) > 50:
        raise UploadRejected("invalid_columns")
    normalized_rows: list[dict[str, str]] = []
    for row in rows:
        normalized: dict[str, str] = {}
        for key in fieldnames:
            value = row.get(key, "")
            if len(key) > 100 or len(value) > 2_000:
                raise UploadRejected("cell_too_large")
            normalized[key] = value
        normalized_rows.append(normalized)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(normalized_rows)
    return await run_import(
        session,
        user_id=user_id,
        filename=source_reference,
        content=stream.getvalue().encode("utf-8"),
        source_type=source_type,
        clock=clock,
        fernet=fernet,
        pepper=pepper,
        mx=mx,
        max_rows=max_rows,
    )


async def _get_or_create_company(session: AsyncSession, name: str) -> Company | None:
    from sqlalchemy import func

    cleaned = " ".join(name.split()).strip()
    if not cleaned:
        return None
    existing = await session.scalar(
        select(Company).where(func.lower(Company.name) == cleaned.casefold())
    )
    if existing:
        return existing
    company = Company(name=cleaned)
    session.add(company)
    await session.flush()
    return company


async def run_import(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    filename: str,
    content: bytes,
    source_type: str,
    clock: Clock,
    fernet: Fernet,
    pepper: bytes,
    mx: MxChecker | None = None,
    max_rows: int | None = None,
) -> ImportSummary:
    rows = parse_xlsx(content) if source_type == "xlsx" else parse_csv(content)
    if max_rows is not None and len(rows) > max_rows:
        # Upload hardening (ARCH §22): refuse before writing anything.
        raise UploadRejected("too_many_rows", f"{len(rows)} > {max_rows}")
    mx = mx or MxChecker()
    batch = ImportBatch(user_id=user_id, source_type=source_type, source_reference=filename)
    session.add(batch)
    await session.flush()
    summary = ImportSummary(batch_id=batch.id, total=len(rows))
    mapping = map_headers(list(rows[0].keys())) if rows else {}
    seen_in_file: set[str] = set()

    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        status, error, contact = "quarantined", None, None
        email_raw = (raw.get(mapping.get("email", ""), "") or "").strip()
        normalized: NormalizedEmail | None = None
        row_hash = ""

        if "email" not in mapping:
            error = "missing_email_column"
        elif not email_raw:
            error = "empty_email"
        else:
            try:
                normalized = normalize_email(email_raw)
                if not syntax_ok(normalized):
                    error = "invalid_syntax"
            except EmailNormalizationError as exc:
                error = f"normalize:{exc}"

        if not error and normalized is not None:
            row_hash = email_hash(pepper, normalized.hash_input)
            if row_hash in seen_in_file:
                status, error = "duplicate", "duplicate_in_file"
            else:
                seen_in_file.add(row_hash)
                existing = await session.scalar(
                    select(Contact.id).where(
                        Contact.user_id == user_id,
                        Contact.normalized_email_hash == row_hash,
                    )
                )
                if existing is not None:
                    status, error = "duplicate", "already_in_contacts"
                else:
                    suppressed = await session.scalar(
                        select(SuppressionEntry.id).where(
                            SuppressionEntry.email_hash == row_hash,
                            SuppressionEntry.active.is_(True),
                        )
                    )
                    if suppressed is not None:
                        error = "suppressed_email"

        if not error and normalized is not None:
            company = await _get_or_create_company(
                session, raw.get(mapping.get("company", ""), "") or ""
            )
            contact = Contact(
                user_id=user_id,
                normalized_email_hash=row_hash,
                email_enc=encrypt_str(fernet, normalized.address),
                display_name=(raw.get(mapping.get("name", ""), "") or "").strip(),
                job_title=(raw.get(mapping.get("title", ""), "") or "").strip() or None,
                company_id=company.id if company else None,
                source_type="manual" if source_type == "paste" else source_type,
                source_reference=f"{filename}#row{i}",
                source_collected_at=clock.now(),
                region=(raw.get(mapping.get("region", ""), "") or "").strip().upper()[:2] or None,
                outreach_basis="b2b_legitimate_interest",
                validation={
                    "syntax_ok": True,
                    "mx_status": mx.check(normalized.domain).status,
                    "disposable": is_disposable(normalized.domain),
                    "checked_at": clock.now().isoformat(),
                },
                status="imported",
            )
            session.add(contact)
            await session.flush()
            for header, value in raw.items():
                if value and str(value).strip():
                    session.add(
                        ContactAttribute(
                            contact_id=contact.id,
                            key=header,
                            value_enc=encrypt_str(fernet, str(value)),
                            original_header=header,
                        )
                    )
            status = "imported"
            summary.imported += 1
        elif error and error.startswith("duplicate") or status == "duplicate":
            summary.duplicates += 1

        if status == "quarantined":
            summary.quarantined.append({"row_no": i, "error": error, "email": email_raw})
        session.add(
            ImportRow(
                batch_id=batch.id,
                row_no=i,
                raw={k: v for k, v in raw.items() if k},
                status=status,
                error=error,
                contact_id=contact.id if contact else None,
            )
        )

    summary.duplicates = summary.duplicates
    batch.counts = {
        "total": summary.total,
        "imported": summary.imported,
        "duplicates": summary.duplicates,
        "quarantined": len(summary.quarantined),
    }
    await audit.record(
        session,
        actor="user:owner",
        action="import.completed",
        entity_type="import_batch",
        entity_id=batch.id,
        detail=batch.counts,
    )
    return summary

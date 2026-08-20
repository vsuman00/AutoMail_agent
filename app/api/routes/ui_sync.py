"""Sync dashboard + conflict resolution UI (plan Phase 5 §4; ARCH §18; D17).

The DB is authoritative; the sheet is an import source and an export target for
platform-owned columns only. This surface shows lag / failures / conflicts,
registers documents, triggers a sync beat per document, and resolves quarantined
conflicts (platform wins / sheet wins / manual) — every resolution is audited.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select

from app.api.routes.ui import ACTOR, Db, FernetDep, render
from app.core.crypto import get_pepper
from app.db.models import (
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SyncAttempt,
    SyncConflict,
    UserAccount,
)
from app.domain import audit
from app.sync import engine
from app.sync.engine import CONFLICT_RESOLUTIONS, PLATFORM_COLUMNS

router = APIRouter(tags=["ui-sync"])

DEFAULT_DIRECTION_MATRIX: dict[str, str] = {
    **{column: "platform_owned" for column in PLATFORM_COLUMNS},
    "email": "revalidate",
    "do_not_contact": "dnc_flag",
}


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def parse_header_map(raw: str) -> dict[str, str]:
    """`email=A,name=B` → {'email': 'A', 'name': 'B'}."""
    mapping: dict[str, str] = {}
    for chunk in raw.split(","):
        if "=" not in chunk:
            continue
        field_name, letter = chunk.split("=", 1)
        field_name, letter = field_name.strip(), letter.strip().upper()
        if field_name and letter:
            mapping[field_name] = letter
    return mapping


@router.get("/ui/sync", response_class=HTMLResponse)
async def sync_dashboard(request: Request, db: Db) -> HTMLResponse:
    from fastapi import HTTPException

    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")

    documents = (await db.execute(select(SpreadsheetDocument))).scalars().all()
    doc_rows: list[dict[str, Any]] = []
    for document in documents:
        doc_rows.append(
            {
                "document": document,
                "mappings": int(
                    await db.scalar(
                        select(func.count())
                        .select_from(SpreadsheetRowMapping)
                        .where(SpreadsheetRowMapping.document_id == document.id)
                    )
                    or 0
                ),
                "pending": int(
                    await db.scalar(
                        select(func.count())
                        .select_from(SyncAttempt)
                        .where(
                            SyncAttempt.document_id == document.id,
                            SyncAttempt.result == "pending",
                        )
                    )
                    or 0
                ),
                "failed": int(
                    await db.scalar(
                        select(func.count())
                        .select_from(SyncAttempt)
                        .where(
                            SyncAttempt.document_id == document.id,
                            SyncAttempt.result == "failed",
                        )
                    )
                    or 0
                ),
                "conflicts": int(
                    await db.scalar(
                        select(func.count())
                        .select_from(SyncConflict)
                        .where(
                            SyncConflict.document_id == document.id,
                            SyncConflict.resolution.is_(None),
                        )
                    )
                    or 0
                ),
            }
        )

    conflicts = (
        await db.execute(
            select(SyncConflict, SpreadsheetRowMapping.external_row_id)
            .join(
                SpreadsheetRowMapping,
                SyncConflict.row_mapping_id == SpreadsheetRowMapping.id,
                isouter=True,
            )
            .where(SyncConflict.resolution.is_(None))
            .order_by(SyncConflict.detected_at.desc())
        )
    ).all()
    return render(
        request,
        "sync.html",
        {
            "documents": doc_rows,
            "conflicts": conflicts,
            "user_id": user_id,
            "matrix_default": DEFAULT_DIRECTION_MATRIX,
        },
    )


@router.post("/ui/sync/documents")
async def register_document(
    request: Request,
    db: Db,
    external_id: Annotated[str, Form()],
    title: Annotated[str, Form()] = "",
    sheet_tab: Annotated[str, Form()] = "Sheet1",
    header_map: Annotated[str, Form()] = "",
) -> RedirectResponse:
    """Register a tracked sheet. Creates the connection row (one per user) and
    the document with the ARCH §18 default direction matrix."""
    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None or not external_id.strip():
        return _redirect("/ui/sync")
    existing = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == external_id.strip())
    )
    if existing is not None:
        return _redirect("/ui/sync")
    connection = await db.scalar(
        select(SpreadsheetConnection).where(SpreadsheetConnection.user_id == user_id).limit(1)
    )
    if connection is None:
        connection = SpreadsheetConnection(user_id=user_id, provider="google_sheets")
        db.add(connection)
        await db.flush()
    document = SpreadsheetDocument(
        user_id=user_id,
        connection_id=connection.id,
        external_id=external_id.strip(),
        title=title.strip() or external_id.strip(),
        sheet_tab=sheet_tab.strip() or "Sheet1",
        header_map=parse_header_map(header_map),
        direction_matrix=dict(DEFAULT_DIRECTION_MATRIX),
    )
    db.add(document)
    await db.flush()
    await audit.record(
        db,
        actor=ACTOR,
        action="spreadsheet.registered",
        entity_type="spreadsheet_document",
        entity_id=document.id,
        detail={"external_id": document.external_id, "sheet_tab": document.sheet_tab},
    )
    await db.commit()
    return _redirect("/ui/sync")


@router.post("/ui/sync/documents/{document_id}/run")
async def run_sync(request: Request, db: Db, document_id: uuid.UUID) -> RedirectResponse:
    """Enqueue a sheet_sync job (the worker runs import + export). Keyed manual
    beats are idempotent within the same second — a double-click is one job."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.db.models import Job

    clock = request.app.state.clock
    tick = int(clock.now().timestamp())
    document = await db.get(SpreadsheetDocument, document_id)
    if document is None:
        return _redirect("/ui/sync")
    await db.execute(
        pg_insert(Job)
        .values(
            queue="sheet_sync",
            payload={"document_id": str(document_id)},
            idempotency_key=f"job:sheet_sync:{document_id}:manual:{tick}",
            correlation_id=document_id,
            run_at=clock.now(),
            visible_at=clock.now(),
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
    )
    await db.commit()
    return _redirect("/ui/sync")


@router.post("/ui/sync/conflicts/{conflict_id}/resolve")
async def resolve_conflict_route(
    request: Request,
    db: Db,
    fernet: FernetDep,
    conflict_id: uuid.UUID,
    resolution: Annotated[str, Form()],
) -> RedirectResponse:
    """Human resolution of a quarantined conflict (D17). Audited; never silent.
    `sheet_wins` only moves data for an email re-validation conflict."""
    conflict = await db.get(SyncConflict, conflict_id)
    if conflict is None or conflict.resolution is not None:
        return _redirect("/ui/sync")
    if resolution not in CONFLICT_RESOLUTIONS:
        return _redirect("/ui/sync")
    await engine.resolve_conflict(
        db,
        conflict=conflict,
        resolution=resolution,
        resolved_by=ACTOR,
        clock=request.app.state.clock,
        fernet=fernet,
        pepper=get_pepper(env=request.app.state.settings.env),
    )
    await db.commit()
    return _redirect("/ui/sync")

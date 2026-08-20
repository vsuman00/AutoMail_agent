"""Spreadsheet sync JSON API (`/api/v1/sync*`) — dashboard, document registration,
manual sync beats, and human conflict resolution (D17). Mirrors ui_sync."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api import serializers as json
from app.api.routes.ui import ACTOR, Db, FernetDep
from app.api.routes.ui_sync import DEFAULT_DIRECTION_MATRIX, parse_header_map
from app.core.crypto import get_pepper
from app.db.models import (
    Job,
    SpreadsheetConnection,
    SpreadsheetDocument,
    SpreadsheetRowMapping,
    SyncAttempt,
    SyncConflict,
    UserAccount,
)
from app.domain import audit
from app.sync import engine
from app.sync.engine import CONFLICT_RESOLUTIONS

router = APIRouter(tags=["api-v1-sync"])


class RegisterDocumentBody(BaseModel):
    external_id: str
    title: str = ""
    sheet_tab: str = "Sheet1"
    header_map: str = ""  # "email=A,name=B" — same microformat as the HTML form


class ResolveConflictBody(BaseModel):
    resolution: str


@router.get("/sync")
async def sync_dashboard(db: Db) -> dict[str, Any]:
    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")

    documents = (await db.execute(select(SpreadsheetDocument))).scalars().all()
    doc_rows: list[dict[str, Any]] = []
    for document in documents:

        async def attempt_count(result: str, doc: SpreadsheetDocument = document) -> int:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(SyncAttempt)
                    .where(SyncAttempt.document_id == doc.id, SyncAttempt.result == result)
                )
                or 0
            )

        doc_rows.append(
            {
                "document": json.sync_document_json(document),
                "mappings": int(
                    await db.scalar(
                        select(func.count())
                        .select_from(SpreadsheetRowMapping)
                        .where(SpreadsheetRowMapping.document_id == document.id)
                    )
                    or 0
                ),
                "pending": await attempt_count("pending"),
                "failed": await attempt_count("failed"),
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
    return {
        "documents": doc_rows,
        "conflicts": [
            json.sync_conflict_json(conflict, external_row_id)
            for conflict, external_row_id in conflicts
        ],
        "resolutions": list(CONFLICT_RESOLUTIONS),
        "matrix_default": DEFAULT_DIRECTION_MATRIX,
    }


@router.post("/sync/documents", status_code=201)
async def register_document(db: Db, body: RegisterDocumentBody) -> dict[str, Any]:
    """Register a tracked sheet: creates the per-user connection row (once) and
    the document with the ARCH §18 default direction matrix."""
    user_id = await db.scalar(select(UserAccount.id).limit(1))
    if user_id is None:
        raise HTTPException(status_code=400, detail="no user — run scripts/seed_dev.py first")
    if not body.external_id.strip():
        raise HTTPException(status_code=400, detail="external_id is required")
    existing = await db.scalar(
        select(SpreadsheetDocument).where(
            SpreadsheetDocument.external_id == body.external_id.strip()
        )
    )
    if existing is not None:
        return {"id": str(existing.id), "already_registered": True}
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
        external_id=body.external_id.strip(),
        title=body.title.strip() or body.external_id.strip(),
        sheet_tab=body.sheet_tab.strip() or "Sheet1",
        header_map=parse_header_map(body.header_map),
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
    return {"id": str(document.id), "already_registered": False}


@router.post("/sync/documents/{document_id}/run")
async def run_sync(request: Request, db: Db, document_id: uuid.UUID) -> dict[str, Any]:
    """Enqueue a sheet_sync job (the worker runs import + export). Keyed manual
    beats are idempotent within the same second — a double-click is one job."""
    clock = request.app.state.clock
    tick = int(clock.now().timestamp())
    document = await db.get(SpreadsheetDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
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
    return {"ok": True}


@router.post("/sync/conflicts/{conflict_id}/resolve")
async def resolve_conflict_route(
    request: Request, db: Db, fernet: FernetDep, conflict_id: uuid.UUID, body: ResolveConflictBody
) -> dict[str, Any]:
    """Human resolution of a quarantined conflict (D17). Audited; never silent."""
    conflict = await db.get(SyncConflict, conflict_id)
    if conflict is None:
        raise HTTPException(status_code=404, detail="conflict not found")
    if conflict.resolution is not None:
        raise HTTPException(status_code=409, detail="conflict already resolved")
    if body.resolution not in CONFLICT_RESOLUTIONS:
        raise HTTPException(
            status_code=400, detail=f"resolution must be one of {CONFLICT_RESOLUTIONS}"
        )
    await engine.resolve_conflict(
        db,
        conflict=conflict,
        resolution=body.resolution,
        resolved_by=ACTOR,
        clock=request.app.state.clock,
        fernet=fernet,
        pepper=get_pepper(env=request.app.state.settings.env),
    )
    await db.commit()
    return {"ok": True, "resolution": body.resolution}

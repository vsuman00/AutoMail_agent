"""Workspace-scoped operation resources (`/api/v1/operations`, Phase 3).

Every route resolves the authenticated principal/workspace context first and
queries are strictly scoped to it — cross-workspace access returns 404, not
the record (DATA_MODEL §12 negative-test contract).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.api.routes.ui import Db
from app.db.models.operations import Operation
from app.services import operation_service, tenancy
from app.services.tenancy import WorkspaceContext

router = APIRouter(tags=["api-v1-operations"])


async def _workspace_context(request: Request, db: Db) -> WorkspaceContext:
    """Resolve the principal/workspace scope for this request.

    Community profile: local token auth (enforced by middleware) maps to the
    installation owner + default workspace. The OIDC resolver replaces this
    dependency when enterprise identity lands — routes don't change.
    """
    return await tenancy.resolve_community_context(db)


ContextDep = Annotated[WorkspaceContext, Depends(_workspace_context)]


class CreateOperationBody(BaseModel):
    op_type: str
    idempotency_key: str
    target_type: str | None = None
    target_id: uuid.UUID | None = None
    progress_total: int | None = None


def _serialize(op: Operation) -> dict[str, Any]:
    return {
        "id": str(op.id),
        "op_type": op.op_type,
        "state": op.state,
        "target_type": op.target_type,
        "target_id": str(op.target_id) if op.target_id else None,
        "current_step": op.current_step,
        "progress_done": op.progress_done,
        "progress_total": op.progress_total,
        "error_code": op.error_code,
        "created_at": op.created_at.isoformat() if op.created_at else None,
        "finished_at": op.finished_at.isoformat() if op.finished_at else None,
    }


@router.get("/operations")
async def list_operations(
    db: Db, context: ContextDep, state: str | None = None, limit: int = 50, offset: int = 0
) -> list[dict[str, Any]]:
    ops = await operation_service.list_operations(
        db, context, state=state, limit=limit, offset=offset
    )
    return [_serialize(op) for op in ops]


@router.post("/operations", status_code=201)
async def create_operation(
    db: Db, context: ContextDep, body: CreateOperationBody
) -> dict[str, Any]:
    op, created = await operation_service.create_operation(
        db,
        context,
        op_type=body.op_type[:60],
        idempotency_key=body.idempotency_key[:200],
        target_type=body.target_type,
        target_id=body.target_id,
        progress_total=body.progress_total,
        actor=f"principal:{context.principal_id}",
    )
    await db.commit()
    return {**_serialize(op), "_created": created}


@router.get("/operations/{operation_id}")
async def get_operation(db: Db, context: ContextDep, operation_id: uuid.UUID) -> dict[str, Any]:
    try:
        op = await operation_service.get_operation(db, context, operation_id)
    except operation_service.OperationNotFound:
        # Scoped 404: existence in another workspace is never disclosed.
        raise HTTPException(status_code=404, detail="operation not found") from None
    return _serialize(op)

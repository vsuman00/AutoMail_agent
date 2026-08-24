"""Workspace-scoped operation resources (`/api/v1/operations`, Phase 3).

Every route resolves the authenticated principal/workspace context first and
queries are strictly scoped to it — cross-workspace access returns 404, not
the record (DATA_MODEL §12 negative-test contract).
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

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
    op_type: str = Field(min_length=1, max_length=60)
    idempotency_key: str = Field(min_length=1, max_length=200)
    request_hash: str | None = Field(default=None, min_length=64, max_length=64)
    target_type: str | None = None
    target_id: uuid.UUID | None = None
    progress_total: int | None = Field(default=None, ge=0)


def operation_json(op: Operation) -> dict[str, Any]:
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
        "detail": op.detail or {},
        "created_at": op.created_at.isoformat() if op.created_at else None,
        "finished_at": op.finished_at.isoformat() if op.finished_at else None,
    }


@router.get("/operations")
async def list_operations(
    db: Db,
    context: ContextDep,
    state: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    bounded_limit = min(max(limit, 1), 200)
    try:
        ops = await operation_service.list_operations(
            db, context, state=state, limit=bounded_limit + 1, cursor=cursor
        )
    except operation_service.OperationCursorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    has_next = len(ops) > bounded_limit
    items = ops[:bounded_limit]
    return {
        "version": "v1",
        "items": [operation_json(op) for op in items],
        "next_cursor": operation_service.encode_operation_cursor(items[-1]) if has_next else None,
    }


@router.post("/operations", status_code=202)
async def create_operation(
    db: Db, context: ContextDep, body: CreateOperationBody
) -> dict[str, Any]:
    try:
        op, created = await operation_service.create_operation(
            db,
            context,
            op_type=body.op_type,
            idempotency_key=body.idempotency_key,
            request_hash=body.request_hash,
            target_type=body.target_type,
            target_id=body.target_id,
            progress_total=body.progress_total,
            actor=f"principal:{context.principal_id}",
        )
    except operation_service.OperationConflict as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return {**operation_json(op), "_created": created}


@router.get("/operations/{operation_id}")
async def get_operation(db: Db, context: ContextDep, operation_id: uuid.UUID) -> dict[str, Any]:
    try:
        op = await operation_service.get_operation(db, context, operation_id)
    except operation_service.OperationNotFound:
        # Scoped 404: existence in another workspace is never disclosed.
        raise HTTPException(status_code=404, detail="operation not found") from None
    return operation_json(op)


@router.post("/operations/{operation_id}/cancel")
async def cancel_operation(
    request: Request, db: Db, context: ContextDep, operation_id: uuid.UUID
) -> dict[str, Any]:
    try:
        op = await operation_service.get_operation(db, context, operation_id)
    except operation_service.OperationNotFound:
        raise HTTPException(status_code=404, detail="operation not found") from None
    await operation_service.cancel_operation(db, op, now=request.app.state.clock.now())
    await db.commit()
    return operation_json(op)


@router.post("/operations/{operation_id}/retry", status_code=202)
async def retry_operation(
    request: Request, db: Db, context: ContextDep, operation_id: uuid.UUID
) -> dict[str, Any]:
    try:
        operation = await operation_service.get_operation(db, context, operation_id)
    except operation_service.OperationNotFound:
        raise HTTPException(status_code=404, detail="operation not found") from None
    if operation.op_type != "campaign.prepare" or operation.state != "failed":
        raise HTTPException(status_code=409, detail="operation_not_retryable")

    from app.db.models import Campaign, CampaignBatch
    from app.services import campaign_preparation_service

    campaign_id = operation.detail.get("campaign_id") if operation.detail else None
    batch_id = operation.detail.get("batch_id") if operation.detail else None
    try:
        campaign = await db.get(Campaign, uuid.UUID(str(campaign_id)))
        batch = await db.get(CampaignBatch, uuid.UUID(str(batch_id)))
    except (ValueError, TypeError):
        campaign = batch = None
    if campaign is None or batch is None or batch.campaign_id != campaign.id:
        raise HTTPException(status_code=409, detail="operation_target_missing")
    try:
        retry, created = await campaign_preparation_service.create_retry_operation(
            db,
            operation=operation,
            campaign=campaign,
            batch=batch,
            context=context,
            clock=request.app.state.clock,
        )
    except ValueError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return {**operation_json(retry), "_created": created}

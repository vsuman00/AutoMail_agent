"""Durable asynchronous operation resources (DATA_MODEL §14; Phase 3).

An ``Operation`` is the user-visible handle for long-running work: imports,
campaign preparation, exports. It survives page reloads and process restarts,
reports progress with stable error codes, and is idempotent per
``(workspace_id, idempotency_key)`` — retrying a request never duplicates work.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models.operations import Operation
from app.domain.error_codes import OPERATION_NOT_FOUND
from app.services.tenancy import WorkspaceContext


class OperationNotFound(LookupError):
    """The operation does not exist in this workspace (never leaks others)."""

    def __init__(self) -> None:
        super().__init__(OPERATION_NOT_FOUND)


async def get_operation(
    session: AsyncSession, context: WorkspaceContext, operation_id: uuid.UUID
) -> Operation:
    """Fetch an operation strictly within the caller's workspace."""
    op = await session.get(Operation, operation_id)
    if op is None or op.workspace_id != context.workspace_id:
        raise OperationNotFound()
    return op


async def find_by_idempotency_key(
    session: AsyncSession, context: WorkspaceContext, idempotency_key: str
) -> Operation | None:
    stmt = select(Operation).where(
        Operation.workspace_id == context.workspace_id,
        Operation.idempotency_key == idempotency_key,
    )
    found: Operation | None = await session.scalar(stmt)
    return found


async def create_operation(
    session: AsyncSession,
    context: WorkspaceContext,
    *,
    op_type: str,
    idempotency_key: str,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    progress_total: int | None = None,
    actor: str = "",
    detail: dict[str, Any] | None = None,
    clock: Clock | None = None,
) -> tuple[Operation, bool]:
    """Create (or return the existing) operation for a workspace-scoped key.

    Returns ``(operation, created)``. Callers should treat ``created=False`` as
    "request already accepted" and return the existing resource unchanged.
    """
    existing = await find_by_idempotency_key(session, context, idempotency_key)
    if existing is not None:
        return existing, False
    op = Operation(
        workspace_id=context.workspace_id,
        op_type=op_type,
        idempotency_key=idempotency_key,
        target_type=target_type,
        target_id=target_id,
        state="queued",
        progress_total=progress_total,
        requester_principal_id=context.principal_id,
        requester_actor=actor[:100],
        detail=detail or {},
    )
    session.add(op)
    await session.flush()
    return op, True


async def start_operation(
    session: AsyncSession, op: Operation, *, step: str, total: int | None = None
) -> Operation:
    if op.state in ("succeeded", "failed", "cancelled"):
        return op  # terminal states are immutable
    op.state = "running"
    op.current_step = step[:100]
    if total is not None:
        op.progress_total = total
    return op


async def report_progress(
    session: AsyncSession, op: Operation, *, done: int, step: str | None = None
) -> Operation:
    op.progress_done = max(op.progress_done, done)
    if step is not None:
        op.current_step = step[:100]
    return op


async def complete_operation(session: AsyncSession, op: Operation, *, now: datetime) -> Operation:
    op.state = "succeeded"
    op.error_code = None
    op.finished_at = now
    return op


async def fail_operation(
    session: AsyncSession, op: Operation, *, error_code: str, now: datetime
) -> Operation:
    op.state = "failed"
    # Stable codes only; free-form exception text must never reach this column.
    op.error_code = error_code.split(".")[-1] if "." not in error_code else error_code
    op.finished_at = now
    return op


async def cancel_operation(session: AsyncSession, op: Operation, *, now: datetime) -> Operation:
    if op.state in ("succeeded", "failed"):
        return op
    op.state = "cancelled"
    op.finished_at = now
    return op


async def list_operations(
    session: AsyncSession,
    context: WorkspaceContext,
    *,
    state: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Operation]:
    """Bounded, server-side filtered listing scoped to the workspace."""
    stmt = (
        select(Operation)
        .where(Operation.workspace_id == context.workspace_id)
        .order_by(Operation.created_at.desc())
        .limit(min(limit, 200))
        .offset(max(offset, 0))
    )
    if state is not None:
        stmt = stmt.where(Operation.state == state)
    return list((await session.scalars(stmt)).all())

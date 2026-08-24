"""Durable asynchronous operation resources (DATA_MODEL §14; Phase 3).

An ``Operation`` is the user-visible handle for long-running work: imports,
campaign preparation, exports. It survives page reloads and process restarts,
reports progress with stable error codes, and is idempotent per
``(workspace_id, idempotency_key)`` — retrying a request never duplicates work.
"""

import base64
import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import Clock
from app.db.models.operations import Operation
from app.domain.error_codes import OPERATION_NOT_FOUND
from app.services.tenancy import WorkspaceContext


class OperationNotFound(LookupError):
    """The operation does not exist in this workspace (never leaks others)."""

    def __init__(self) -> None:
        super().__init__(OPERATION_NOT_FOUND)


class OperationConflict(RuntimeError):
    """An idempotency key was reused for a different request."""

    def __init__(self) -> None:
        super().__init__("operation_request_conflict")


class OperationCursorError(ValueError):
    def __init__(self) -> None:
        super().__init__("invalid_operation_cursor")


TERMINAL_STATES = {"succeeded", "failed", "cancelled"}


def _default_request_hash(
    *,
    op_type: str,
    target_type: str | None,
    target_id: uuid.UUID | None,
    progress_total: int | None,
    detail: dict[str, Any] | None,
) -> str:
    payload = {
        "op_type": op_type,
        "target_type": target_type,
        "target_id": str(target_id) if target_id else None,
        "progress_total": progress_total,
        "detail": detail or {},
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def encode_operation_cursor(op: Operation) -> str:
    if op.created_at is None:
        raise OperationCursorError()
    raw = f"{op.created_at.isoformat()}|{op.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_operation_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        timestamp, operation_id = raw.rsplit("|", 1)
        return datetime.fromisoformat(timestamp), uuid.UUID(operation_id)
    except (ValueError, UnicodeDecodeError):
        raise OperationCursorError() from None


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
    request_hash: str | None = None,
    clock: Clock | None = None,
) -> tuple[Operation, bool]:
    """Create (or return the existing) operation for a workspace-scoped key.

    Returns ``(operation, created)``. Callers should treat ``created=False`` as
    "request already accepted" and return the existing resource unchanged.
    """
    explicit_hash = request_hash is not None
    resolved_hash = request_hash or _default_request_hash(
        op_type=op_type,
        target_type=target_type,
        target_id=target_id,
        progress_total=progress_total,
        detail=detail,
    )
    operation_id = uuid.uuid4()
    result = await session.execute(
        pg_insert(Operation)
        .values(
            id=operation_id,
            workspace_id=context.workspace_id,
            op_type=op_type,
            idempotency_key=idempotency_key,
            request_hash=resolved_hash,
            target_type=target_type,
            target_id=target_id,
            state="queued",
            progress_total=progress_total,
            requester_principal_id=context.principal_id,
            requester_actor=actor[:100],
            detail=detail or {},
        )
        .on_conflict_do_nothing(index_elements=["workspace_id", "idempotency_key"])
        .returning(Operation.id)
    )
    if result.scalar_one_or_none() is not None:
        op = await session.get(Operation, operation_id)
        assert op is not None
        return op, True

    existing = await find_by_idempotency_key(session, context, idempotency_key)
    if existing is None or (
        explicit_hash and existing.request_hash and existing.request_hash != resolved_hash
    ):
        raise OperationConflict()
    return existing, False


async def start_operation(
    session: AsyncSession, op: Operation, *, step: str, total: int | None = None
) -> Operation:
    if op.state in TERMINAL_STATES:
        return op  # terminal states are immutable
    op.state = "running"
    op.current_step = step[:100]
    if total is not None:
        op.progress_total = total
    return op


async def report_progress(
    session: AsyncSession, op: Operation, *, done: int, step: str | None = None
) -> Operation:
    if op.state in TERMINAL_STATES:
        return op
    bounded = max(done, 0)
    if op.progress_total is not None:
        bounded = min(bounded, op.progress_total)
    op.progress_done = max(op.progress_done, bounded)
    if step is not None:
        op.current_step = step[:100]
    return op


async def complete_operation(session: AsyncSession, op: Operation, *, now: datetime) -> Operation:
    if op.state in TERMINAL_STATES:
        return op
    op.state = "succeeded"
    op.error_code = None
    op.finished_at = now
    return op


async def fail_operation(
    session: AsyncSession, op: Operation, *, error_code: str, now: datetime
) -> Operation:
    if op.state in TERMINAL_STATES:
        return op
    op.state = "failed"
    # Stable codes only; free-form exception text must never reach this column.
    op.error_code = error_code.split(".")[-1] if "." not in error_code else error_code
    op.finished_at = now
    return op


async def cancel_operation(session: AsyncSession, op: Operation, *, now: datetime) -> Operation:
    if op.state in TERMINAL_STATES:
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
    cursor: str | None = None,
) -> list[Operation]:
    """Bounded, server-side filtered listing scoped to the workspace."""
    stmt = (
        select(Operation)
        .where(Operation.workspace_id == context.workspace_id)
        .order_by(Operation.created_at.desc(), Operation.id.desc())
        .limit(min(limit, 200))
    )
    if state is not None:
        stmt = stmt.where(Operation.state == state)
    if cursor is not None:
        created_at, operation_id = _decode_operation_cursor(cursor)
        stmt = stmt.where(
            (Operation.created_at < created_at)
            | ((Operation.created_at == created_at) & (Operation.id < operation_id))
        )
    return list((await session.scalars(stmt)).all())

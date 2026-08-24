"""Durable operation resources (Phase 3; DATA_MODEL §14).

- creation is idempotent per (workspace, idempotency_key);
- lifecycle transitions are one-way and terminal states immutable;
- reads are strictly workspace-scoped: other workspaces' operations 404.
"""

import asyncio
import uuid

import pytest

from app.domain.error_codes import PROVIDER_UNAVAILABLE
from app.services import operation_service, tenancy
from app.services.operation_service import (
    OperationConflict,
    OperationCursorError,
    OperationNotFound,
)
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


async def _context(db):
    return await tenancy.resolve_community_context(db)


async def test_create_is_idempotent_per_workspace_key(db, clock) -> None:
    ctx = await _context(db)
    op1, created1 = await operation_service.create_operation(
        db,
        ctx,
        op_type="campaign.prepare",
        idempotency_key="prep-42",
        progress_total=10,
        actor="user:owner",
        clock=clock,
    )
    await db.commit()
    assert created1 is True
    assert op1.state == "queued"

    # Same key → same resource, no duplicate.
    op2, created2 = await operation_service.create_operation(
        db, ctx, op_type="campaign.prepare", idempotency_key="prep-42", clock=clock
    )
    await db.commit()
    assert created2 is False
    assert op2.id == op1.id


async def test_concurrent_same_key_is_one_operation_and_hash_conflicts(
    db, db_factory, clock
) -> None:
    ctx = await _context(db)
    await db.commit()

    async def create_in_session():
        async with db_factory() as session:
            op, created = await operation_service.create_operation(
                session,
                ctx,
                op_type="campaign.prepare",
                idempotency_key="concurrent-1",
                request_hash="a" * 64,
                clock=clock,
            )
            await session.commit()
            return op.id, created

    results = await asyncio.gather(create_in_session(), create_in_session())
    assert len({result[0] for result in results}) == 1
    assert sum(result[1] for result in results) == 1

    async with db_factory() as session:
        ctx = await _context(session)
        with pytest.raises(OperationConflict, match="operation_request_conflict"):
            await operation_service.create_operation(
                session,
                ctx,
                op_type="campaign.prepare",
                idempotency_key="concurrent-1",
                request_hash="b" * 64,
                clock=clock,
            )


async def test_lifecycle_transitions_and_stable_error_code(db, clock) -> None:
    from datetime import timedelta

    from app.core.clock import FrozenClock

    ctx = await _context(db)
    op, _ = await operation_service.create_operation(
        db, ctx, op_type="import.run", idempotency_key="imp-1", clock=clock
    )

    await operation_service.start_operation(db, op, step="validating", total=5)
    await operation_service.report_progress(db, op, done=3, step="drafting")
    assert op.state == "running"
    assert op.progress_done == 3

    later = FrozenClock(clock.now() + timedelta(hours=1))
    await operation_service.fail_operation(db, op, error_code=PROVIDER_UNAVAILABLE, now=later.now())
    await db.commit()
    assert op.state == "failed"
    assert op.error_code == "provider.unavailable"  # stable code, not exception text
    assert op.finished_at is not None


async def test_terminal_states_are_immutable(db, clock) -> None:
    from datetime import timedelta

    from app.core.clock import FrozenClock

    ctx = await _context(db)
    op, _ = await operation_service.create_operation(
        db, ctx, op_type="export.run", idempotency_key="exp-1", clock=clock
    )
    later = FrozenClock(clock.now() + timedelta(minutes=5))
    await operation_service.complete_operation(db, op, now=later.now())

    await operation_service.start_operation(db, op, step="nope")
    await operation_service.cancel_operation(db, op, now=later.now())
    assert op.state == "succeeded"  # unchanged

    await operation_service.report_progress(db, op, done=100, step="nope")
    await operation_service.fail_operation(db, op, error_code=PROVIDER_UNAVAILABLE, now=later.now())
    assert op.state == "succeeded" and op.progress_done == 0


async def test_progress_is_monotonic_and_bounded(db, clock) -> None:
    ctx = await _context(db)
    op, _ = await operation_service.create_operation(
        db, ctx, op_type="import.run", idempotency_key="progress-1", progress_total=3, clock=clock
    )
    await operation_service.report_progress(db, op, done=8, step="too-far")
    await operation_service.report_progress(db, op, done=1, step="backward")
    assert op.progress_done == 3
    assert op.current_step == "backward"


async def test_operation_listing_uses_opaque_cursor(db, clock) -> None:
    ctx = await _context(db)
    op, _ = await operation_service.create_operation(
        db, ctx, op_type="import.run", idempotency_key="cursor-1", clock=clock
    )
    await db.commit()
    await db.refresh(op)

    page = await operation_service.list_operations(
        db, ctx, limit=1, cursor=operation_service.encode_operation_cursor(op)
    )
    assert page == []
    with pytest.raises(OperationCursorError, match="invalid_operation_cursor"):
        await operation_service.list_operations(db, ctx, cursor="not-a-cursor")


async def test_reads_never_leak_other_workspaces(db, base, clock) -> None:
    ctx = await _context(db)
    op, _ = await operation_service.create_operation(
        db, ctx, op_type="campaign.prepare", idempotency_key="scoped-1", clock=clock
    )
    await db.commit()

    fetched = await operation_service.get_operation(db, ctx, op.id)
    assert fetched.id == op.id

    # A different workspace context cannot see or even confirm existence.
    stranger = tenancy.WorkspaceContext(
        principal_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        organization_id=ctx.organization_id,
        role_slug="admin",
    )
    with pytest.raises(OperationNotFound):
        await operation_service.get_operation(db, stranger, op.id)

    listings = await operation_service.list_operations(db, stranger)
    assert listings == []

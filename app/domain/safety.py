"""Scoped safety controls (ADR-014). Humans set/clear; the gate checks."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SafetyControl


async def halted_scopes(
    session: AsyncSession, *, identity_id: uuid.UUID, campaign_id: uuid.UUID
) -> list[str]:
    """Which halt scopes currently apply to this send? ([] means clear.)"""
    rows = (
        await session.execute(select(SafetyControl).where(SafetyControl.halted.is_(True)))
    ).scalars()
    active: list[str] = []
    for row in rows:
        if row.scope == "global":
            active.append("global")
        elif row.scope == "identity" and row.scope_id == identity_id:
            active.append("identity")
        elif row.scope == "campaign" and row.scope_id == campaign_id:
            active.append("campaign")
    return active


async def _find(
    session: AsyncSession, scope: str, scope_id: uuid.UUID | None
) -> SafetyControl | None:
    condition = (
        SafetyControl.scope_id.is_(None) if scope_id is None else SafetyControl.scope_id == scope_id
    )
    result: SafetyControl | None = await session.scalar(
        select(SafetyControl).where(SafetyControl.scope == scope, condition)
    )
    return result


async def set_halt(
    session: AsyncSession,
    *,
    scope: str,
    scope_id: uuid.UUID | None,
    reason: str,
    set_by: str,
) -> SafetyControl:
    row = await _find(session, scope, scope_id)
    if row is None:
        row = SafetyControl(scope=scope, scope_id=scope_id)
        session.add(row)
    row.halted = True
    row.reason = reason
    row.set_by = set_by  # always a human id or "system:tripwire" — never an agent
    row.cleared_by = None
    row.cleared_at = None
    return row


async def clear_halt(
    session: AsyncSession, *, scope: str, scope_id: uuid.UUID | None, cleared_by: str
) -> bool:
    row = await _find(session, scope, scope_id)
    if row is None or not row.halted:
        return False
    row.halted = False
    row.cleared_by = cleared_by
    return True

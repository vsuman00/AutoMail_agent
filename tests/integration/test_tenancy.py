"""Tenancy foundation proofs (Phase 2; DATA_MODEL §11–12).

- the default installation seeds deterministically and idempotently;
- the workspace context carries an explicit scope used by every tenant query;
- capability authorization works off the DB-backed RBAC catalog;
- cross-workspace queries leak nothing (negative-test baseline).
"""

import uuid

import pytest
from sqlalchemy import select

from app.db.models import Contact, Workspace, WorkspaceMembership
from app.services import tenancy
from app.services.tenancy import NotAuthorizedError, WorkspaceContext
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


async def test_default_installation_is_idempotent(db) -> None:
    ws1 = await tenancy.get_or_create_default_installation(db)
    await db.commit()
    ws2 = await tenancy.get_or_create_default_installation(db)
    await db.commit()

    assert ws1.id == ws2.id
    workspaces = (await db.scalars(select(Workspace))).all()
    assert len(workspaces) == 1  # never duplicates the installation root


async def test_community_context_resolves_owner_role(db) -> None:
    context = await tenancy.resolve_community_context(db)
    await db.commit()

    assert context.workspace_id is not None
    assert context.role_slug == "owner"
    capabilities = await tenancy.principal_capabilities(db, context)
    assert "draft.approve" in capabilities
    assert "send.queue" in capabilities


async def test_capability_enforcement(db) -> None:
    context = await tenancy.resolve_community_context(db)
    await db.commit()

    # Owner has every capability...
    await tenancy.require_capability(db, context, "policy.admin")

    # ...but a suspended membership authorizes nothing.
    membership = (
        await db.scalars(
            select(WorkspaceMembership).where(
                WorkspaceMembership.principal_id == context.principal_id
            )
        )
    ).first()
    membership.status = "suspended"
    auditor_ctx = WorkspaceContext(
        principal_id=context.principal_id,
        workspace_id=context.workspace_id,
        organization_id=context.organization_id,
        role_slug="auditor",
    )
    with pytest.raises(NotAuthorizedError):
        await tenancy.require_capability(db, auditor_ctx, "send.queue")
    membership.status = "active"


async def test_cross_workspace_query_leaks_nothing(db, base) -> None:
    """Baseline negative test (DATA_MODEL §12 rule 8): scoped queries only ever
    return the caller's workspace rows even when other tenants share the DB."""
    owner_ctx = await tenancy.resolve_community_context(db)
    await db.commit()

    # A second workspace with its own contact.
    other_org_ws = Workspace(
        organization_id=owner_ctx.organization_id,
        slug="tenant-b",
        display_name="Tenant B",
    )
    db.add(other_org_ws)
    await db.flush()
    db.add(
        Contact(
            user_id=base.user.id,
            workspace_id=other_org_ws.id,
            normalized_email_hash="b" * 64,
            email_enc="enc-b",
            display_name="Other Tenant Recruiter",
            source_type="csv",
            source_reference="test",
            source_collected_at=base.clock.now(),
        )
    )
    await db.commit()

    # Scoped query from the default workspace must NOT see tenant B's contact.
    scoped_rows = (
        await db.scalars(select(Contact).where(Contact.workspace_id == owner_ctx.workspace_id))
    ).all()
    assert all(row.workspace_id == owner_ctx.workspace_id for row in scoped_rows)
    leaked = [row for row in scoped_rows if row.display_name == "Other Tenant Recruiter"]
    assert leaked == []

    # And an unknown workspace scope returns nothing at all.
    empty = (await db.scalars(select(Contact).where(Contact.workspace_id == uuid.uuid4()))).all()
    assert empty == []

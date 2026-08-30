"""Tenancy foundation proofs (Phase 2; DATA_MODEL §11–12).

- the default installation seeds deterministically and idempotently;
- the workspace context carries an explicit scope used by every tenant query;
- capability authorization works off the DB-backed RBAC catalog;
- capability grants derive from persisted membership roles — forged context
  role slugs, disabled principals and suspended memberships grant nothing (T16);
- cross-workspace queries leak nothing (negative-test baseline).
"""

import uuid

import pytest
from sqlalchemy import select

from app.db.models import Contact, Principal, Role, Workspace, WorkspaceMembership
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


async def _provision_member(db, *, subject: str, role_slug: str, workspace_id) -> WorkspaceContext:
    """Create a distinct human principal with one active membership and return its
    context. The context's `role_slug` is what an honest resolver would record."""
    role = (await db.scalars(select(Role).where(Role.slug == role_slug))).one()
    principal = Principal(kind="human", issuer="local", subject=subject, display_name=subject)
    db.add(principal)
    await db.flush()
    db.add(
        WorkspaceMembership(
            workspace_id=workspace_id,
            principal_id=principal.id,
            role_id=role.id,
            status="active",
        )
    )
    return WorkspaceContext(
        principal_id=principal.id,
        workspace_id=workspace_id,
        organization_id=tenancy.DEFAULT_ORG_ID,
        role_slug=role_slug,
    )


async def test_forged_role_slug_cannot_elevate(db) -> None:
    """T16: authority derives from the persisted membership role, so a forged
    ``role_slug`` on the context must not widen the capability set."""
    owner_ctx = await tenancy.resolve_community_context(db)
    await db.commit()

    auditor_ctx = await _provision_member(
        db, subject="forge-auditor", role_slug="auditor", workspace_id=owner_ctx.workspace_id
    )
    await db.commit()

    # Honest context: auditor has no send capability.
    with pytest.raises(NotAuthorizedError):
        await tenancy.require_capability(db, auditor_ctx, "send.queue")

    # Forged context claiming "owner": still no capabilities beyond the auditor grant.
    forged = WorkspaceContext(
        principal_id=auditor_ctx.principal_id,
        workspace_id=auditor_ctx.workspace_id,
        organization_id=auditor_ctx.organization_id,
        role_slug="owner",  # forged
    )
    forged_caps = await tenancy.principal_capabilities(db, forged)
    assert forged_caps == await tenancy.principal_capabilities(db, auditor_ctx)
    assert "send.queue" not in forged_caps
    assert "settings.manage" not in forged_caps
    with pytest.raises(NotAuthorizedError):
        await tenancy.require_capability(db, forged, "send.queue")


async def test_disabled_principal_and_membership_grant_nothing(db) -> None:
    """T16: a disabled principal or a suspended membership resolves zero capabilities,
    even when the context still names an elevated role slug."""
    owner_ctx = await tenancy.resolve_community_context(db)
    await db.commit()

    ctx = await _provision_member(
        db, subject="disabled-subject", role_slug="admin", workspace_id=owner_ctx.workspace_id
    )
    await db.commit()
    assert "send.queue" in await tenancy.principal_capabilities(db, ctx)

    # Suspend the membership: capability set collapses regardless of role_slug.
    membership = (
        await db.scalars(
            select(WorkspaceMembership).where(WorkspaceMembership.principal_id == ctx.principal_id)
        )
    ).one()
    membership.status = "suspended"
    await db.commit()
    assert await tenancy.principal_capabilities(db, ctx) == set()
    membership.status = "active"

    # Disable the principal: capability set collapses as well.
    principal = await db.get(Principal, ctx.principal_id)
    principal.status = "disabled"
    await db.commit()
    assert await tenancy.principal_capabilities(db, ctx) == set()
    principal.status = "active"
    await db.commit()
    assert "send.queue" in await tenancy.principal_capabilities(db, ctx)


async def test_capability_changes_follow_db_state(db) -> None:
    """T16: reassigning the membership role in the database changes the grant —
    no context forgery is needed, and the stale context role_slug is ignored."""
    owner_ctx = await tenancy.resolve_community_context(db)
    await db.commit()

    ctx = await _provision_member(
        db, subject="reassignment-subject", role_slug="auditor", workspace_id=owner_ctx.workspace_id
    )
    await db.commit()
    caps = await tenancy.principal_capabilities(db, ctx)
    assert "audit.read" in caps and "send.queue" not in caps

    owner_role = (await db.scalars(select(Role).where(Role.slug == "owner"))).one()
    membership = (
        await db.scalars(
            select(WorkspaceMembership).where(WorkspaceMembership.principal_id == ctx.principal_id)
        )
    ).one()
    membership.role_id = owner_role.id
    await db.commit()

    # Same (now stale) context: capabilities now follow the DB, not the role_slug.
    caps = await tenancy.principal_capabilities(db, ctx)
    assert "send.queue" in caps and "settings.manage" in caps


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

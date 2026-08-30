"""Tenancy services (DATA_MODEL §11–12; IMPLEMENTATION_PLAN Phase 2).

Community/self-hosted mode runs exactly one organization and one workspace.
``get_or_create_default_installation`` is the idempotent bootstrap used by the
migration, the seed script and the request-context resolver; it seeds:

- one organization + default workspace (deterministic well-known UUIDs);
- the role catalog and permission/role mapping;
- a `local` owner principal with an active membership.

Authorization is enforced at command/query boundaries via
``principal_capabilities``/``require_capability`` — route checks alone are
insufficient (DATA_MODEL §11 role/permission contract).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.tenancy import (
    DEFAULT_ORG_ID,
    DEFAULT_PRINCIPAL_ID,
    DEFAULT_WORKSPACE_ID,
    Organization,
    Permission,
    Principal,
    Role,
    RolePermission,
    Workspace,
    WorkspaceMembership,
)

# Stable capability strings (DATA_MODEL §11). The seeded catalog matches this
# map 1:1; new capabilities are added here first, then backfilled into the DB
# by migration or bootstrap.
ROLE_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "owner": (
        "contact.write",
        "campaign.admin",
        "draft.review",
        "draft.approve",
        "send.queue",
        "safety.halt",
        "safety.resume",
        "settings.manage",
        "pii.export",
        "policy.admin",
        "audit.read",
        "operation.read",
    ),
    "admin": (
        "contact.write",
        "campaign.admin",
        "draft.review",
        "draft.approve",
        "send.queue",
        "safety.halt",
        "safety.resume",
        "settings.manage",
        "audit.read",
        "operation.read",
    ),
    "reviewer": (
        "draft.review",
        "draft.approve",
        "operation.read",
    ),
    "operator": (
        "contact.write",
        "send.queue",
        "operation.read",
    ),
    "auditor": (
        "audit.read",
        "operation.read",
    ),
    "service": (
        "contact.write",
        "send.queue",
        "operation.read",
    ),
}


@dataclass(frozen=True)
class WorkspaceContext:
    """The authenticated principal/workspace scope for one request/command.

    ``role_slug`` is **descriptive only** — it records the role the resolver saw
    for logging/UI. It never grants authority: capabilities are derived from the
    membership's persisted role in the database (see ``principal_capabilities``),
    so forging this field cannot elevate permissions (T16).
    """

    principal_id: uuid.UUID
    workspace_id: uuid.UUID
    organization_id: uuid.UUID
    role_slug: str

    def scoped(self) -> dict[str, uuid.UUID]:
        """Filters every tenant-owned query must include."""
        return {"workspace_id": self.workspace_id}


async def _role_slug_for(
    session: AsyncSession, principal_id: uuid.UUID, workspace_id: uuid.UUID
) -> str | None:
    membership = await _authorized_membership(session, principal_id, workspace_id)
    if membership is None:
        return None
    role = await session.get(Role, membership.role_id)
    return role.slug if role else None


async def _authorized_membership(
    session: AsyncSession, principal_id: uuid.UUID, workspace_id: uuid.UUID
) -> WorkspaceMembership | None:
    """The membership that authorizes ``principal_id`` in ``workspace_id``.

    This is the single source of authority capability resolution (T16). It fails
    closed — returns ``None`` — unless every link of the chain is live: an active
    membership with a resolvable role, an active principal, an active workspace in
    an active organization. Anything inactive or missing grants nothing.
    """
    membership = await session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.principal_id == principal_id,
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.status == "active",
        )
    )
    if membership is None:
        return None
    if await session.get(Role, membership.role_id) is None:
        return None
    principal = await session.get(Principal, principal_id)
    if principal is None or principal.status != "active":
        return None
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None or workspace.status != "active":
        return None
    organization = await session.get(Organization, workspace.organization_id)
    if organization is None or organization.status != "active":
        return None
    return membership


async def get_or_create_default_installation(session: AsyncSession) -> Workspace:
    """Idempotently seed org/workspace/principal/membership/RBAC catalog.

    Safe to call repeatedly (bootstrap, seed script, context resolution): every
    step is a get-or-create on a natural key. Commits nothing — the caller
    controls the transaction boundary.
    """
    org = await session.get(Organization, DEFAULT_ORG_ID)
    if org is None:
        session.add(
            Organization(id=DEFAULT_ORG_ID, slug="default", display_name="Default Organization")
        )
        await session.flush()

    workspace = await session.get(Workspace, DEFAULT_WORKSPACE_ID)
    if workspace is None:
        workspace = Workspace(
            id=DEFAULT_WORKSPACE_ID,
            organization_id=DEFAULT_ORG_ID,
            slug="default",
            display_name="Default Workspace",
        )
        session.add(workspace)
        await session.flush()

    # RBAC catalog (stable slugs; idempotent).
    roles: dict[str, Role] = {}
    for slug in ROLE_CAPABILITIES:
        role = (await session.scalars(select(Role).where(Role.slug == slug))).first()
        if role is None:
            role = Role(slug=slug, description=f"{slug} role")
            session.add(role)
            await session.flush()
        roles[slug] = role

    for slug, capabilities in ROLE_CAPABILITIES.items():
        for cap in capabilities:
            perm = (await session.scalars(select(Permission).where(Permission.slug == cap))).first()
            if perm is None:
                perm = Permission(slug=cap)
                session.add(perm)
                await session.flush()
            exists = await session.scalar(
                select(RolePermission.id).where(
                    RolePermission.role_id == roles[slug].id,
                    RolePermission.permission_id == perm.id,
                )
            )
            if exists is None:
                session.add(RolePermission(role_id=roles[slug].id, permission_id=perm.id))

    principal = await session.get(Principal, DEFAULT_PRINCIPAL_ID)
    if principal is None:
        principal = Principal(
            id=DEFAULT_PRINCIPAL_ID,
            kind="human",
            issuer="local",
            subject="owner",
            display_name="Local Owner",
        )
        session.add(principal)
        await session.flush()

    membership_exists = await session.scalar(
        select(WorkspaceMembership.id).where(
            WorkspaceMembership.workspace_id == DEFAULT_WORKSPACE_ID,
            WorkspaceMembership.principal_id == DEFAULT_PRINCIPAL_ID,
        )
    )
    if membership_exists is None:
        session.add(
            WorkspaceMembership(
                workspace_id=DEFAULT_WORKSPACE_ID,
                principal_id=DEFAULT_PRINCIPAL_ID,
                role_id=roles["owner"].id,
            )
        )

    return workspace


async def resolve_community_context(session: AsyncSession) -> WorkspaceContext:
    """Resolve the local single-owner context until OIDC lands (ADR-022).

    Community profile: the local API token authenticates the installation
    owner, who maps to the default workspace. Enterprise identity swaps this
    resolver without changing the WorkspaceContext contract.
    """
    workspace = await get_or_create_default_installation(session)
    role_slug = await _role_slug_for(session, DEFAULT_PRINCIPAL_ID, workspace.id)
    return WorkspaceContext(
        principal_id=DEFAULT_PRINCIPAL_ID,
        workspace_id=workspace.id,
        organization_id=workspace.organization_id,
        role_slug=role_slug or "owner",
    )


class WorkspaceNotFound(LookupError):
    """Workspace selection resolves to nothing the principal may see (T17).

    Raised for missing, inactive and foreign workspaces alike so HTTP layers
    return one shaped 404 without disclosing whether the workspace exists.
    """


class MembershipNotAuthorized(PermissionError):
    """Principal is authenticated but its membership is missing or inactive (T17)."""


async def resolve_workspace_for_principal(
    session: AsyncSession, *, principal_id: uuid.UUID, workspace_id: uuid.UUID
) -> WorkspaceContext:
    """Resolve an explicit workspace selection against the principal's rights.

    Fail-closed mapping (T17): unknown/inactive workspace, or a workspace the
    principal simply has no membership in → ``WorkspaceNotFound`` (404, no
    existence leak); disabled principal or suspended membership →
    ``MembershipNotAuthorized`` (403).
    """
    workspace = await session.get(Workspace, workspace_id)
    organization = await session.get(Organization, workspace.organization_id) if workspace else None
    if (
        workspace is None
        or workspace.status != "active"
        or organization is None
        or organization.status != "active"
    ):
        raise WorkspaceNotFound("workspace unavailable")
    principal = await session.get(Principal, principal_id)
    if principal is None or principal.status != "active":
        raise MembershipNotAuthorized("principal inactive")
    membership = await session.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace.id,
            WorkspaceMembership.principal_id == principal_id,
        )
    )
    if membership is None:
        raise WorkspaceNotFound("not a member")  # foreign workspace: no existence leak
    if membership.status != "active":
        raise MembershipNotAuthorized("membership inactive")
    role = await session.get(Role, membership.role_id)
    return WorkspaceContext(
        principal_id=principal.id,
        workspace_id=workspace.id,
        organization_id=workspace.organization_id,
        role_slug=role.slug if role else "",
    )


async def principal_capabilities(session: AsyncSession, context: WorkspaceContext) -> set[str]:
    """Capability set granted to the context's principal in its workspace (T16).

    The authoritative role is the membership's **persisted** ``role_id`` resolved
    through ``_authorized_membership`` — never ``context.role_slug``. The role_slug
    carried on the context is descriptive only (for logging/UI); a forged context
    cannot elevate permissions because the grant is derived from the database row,
    and the whole principal→membership→workspace chain must be active.
    """
    membership = await _authorized_membership(session, context.principal_id, context.workspace_id)
    if membership is None:
        return set()
    rows = await session.execute(
        select(Permission.slug)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == membership.role_id)
    )
    return {row[0] for row in rows}


class NotAuthorizedError(PermissionError):
    """Raised when a command boundary lacks the required capability."""


async def require_capability(
    session: AsyncSession, context: WorkspaceContext, capability: str
) -> None:
    capabilities = await principal_capabilities(session, context)
    if capability not in capabilities:
        raise NotAuthorizedError(f"missing capability: {capability}")

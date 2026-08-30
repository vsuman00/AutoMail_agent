"""Authoritative request-context dependencies (T17).

Every protected `/api/v1` route resolves the principal/workspace context exactly
once per request through :data:`ContextDep`; FastAPI caches dependency results
per request, so a route that additionally declares capability dependencies never
resolves twice.

Community profile: the local API token (verified by the `token_auth` middleware
before any route runs) authenticates the installation owner, who maps to the
default workspace — and to nothing else. An optional `X-Automail-Workspace`
selector names a workspace explicitly; it must be active and the principal must
hold an active membership in it. Unknown and foreign workspaces collapse into one
shaped 404 so workspace existence is never disclosed; a suspended membership or
disabled principal is a 403.

Enterprise identity (OIDC, T28) replaces the resolver underneath — routes and
their dependency declarations don't change.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request

from app.api.routes.ui import Db
from app.db.models.tenancy import DEFAULT_PRINCIPAL_ID
from app.services import tenancy
from app.services.tenancy import WorkspaceContext

WORKSPACE_HEADER = "x-automail-workspace"


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": code, "detail": message})


async def resolve_workspace_context(request: Request, db: Db) -> WorkspaceContext:
    """Resolve the authenticated principal's workspace scope for this request."""
    selector = request.headers.get(WORKSPACE_HEADER, "").strip()
    if not selector:
        # Community profile: local token ⇒ default installation owner + workspace.
        return await tenancy.resolve_community_context(db)
    try:
        workspace_id = uuid.UUID(selector)
    except ValueError:
        raise _error(404, "workspace.not_found", "workspace not found") from None
    try:
        # Community profile authenticates exactly one principal: the installation
        # owner. T28 (OIDC) replaces this constant with the authenticated identity.
        return await tenancy.resolve_workspace_for_principal(
            db, principal_id=DEFAULT_PRINCIPAL_ID, workspace_id=workspace_id
        )
    except tenancy.WorkspaceNotFound:
        raise _error(404, "workspace.not_found", "workspace not found") from None
    except tenancy.MembershipNotAuthorized:
        raise _error(403, "authz.not_authorized", "membership inactive") from None


ContextDep = Annotated[WorkspaceContext, Depends(resolve_workspace_context)]


def require_capability(
    capability: str,
) -> Callable[..., Coroutine[Any, Any, WorkspaceContext]]:
    """Build a dependency that reuses the cached request context and enforces one
    capability against the DB-backed RBAC catalog. Missing capability → 403 with
    the stable `authz.not_authorized` code; the context is returned so the route
    receives the scoped principal/workspace identity."""

    async def _dep(db: Db, context: ContextDep) -> WorkspaceContext:
        try:
            await tenancy.require_capability(db, context, capability)
        except tenancy.NotAuthorizedError:
            raise _error(403, "authz.not_authorized", f"missing capability: {capability}") from None
        return context

    return _dep

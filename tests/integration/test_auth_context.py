"""Authoritative request-context dependency contract (T17).

HTTP-layer coverage for valid, absent, inactive and foreign workspace contexts:
the community token maps only to the default owner membership, unknown and
foreign workspaces collapse into one shaped 404 (no existence leak), a suspended
membership is a 403, and capability dependencies enforce the DB-backed catalog.
"""

import uuid
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.dependencies import WORKSPACE_HEADER, ContextDep, require_capability
from app.core.config import Settings
from app.db.models import Role, Workspace, WorkspaceMembership
from app.db.models.tenancy import DEFAULT_PRINCIPAL_ID, DEFAULT_WORKSPACE_ID
from app.main import create_app
from app.services import operation_service, tenancy
from app.services.tenancy import WorkspaceContext
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]


@pytest.fixture
async def api_app(db_factory) -> FastAPI:
    app = create_app(Settings(env="dev", llm_mode="off"))
    app.state.session_factory = db_factory
    probe = APIRouter()

    SendQueueDep = Annotated[WorkspaceContext, Depends(require_capability("send.queue"))]

    @probe.get("/probe/send-queue")
    async def probe_send_queue(context: SendQueueDep) -> dict:
        return {"workspace_id": str(context.workspace_id), "role": context.role_slug}

    @probe.get("/probe/context")
    async def probe_context(context: ContextDep) -> dict:
        return {
            "workspace_id": str(context.workspace_id),
            "principal_id": str(context.principal_id),
        }

    app.include_router(probe, prefix="/api/v1")
    return app


@pytest.fixture
async def api(api_app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=api_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def _seed(db) -> None:
    await tenancy.get_or_create_default_installation(db)
    await db.commit()


async def _add_workspace(db, *, slug: str) -> Workspace:
    ws = Workspace(
        organization_id=(await tenancy.get_or_create_default_installation(db)).organization_id,
        slug=slug,
        display_name=slug,
    )
    db.add(ws)
    await db.commit()
    return ws


async def _add_membership(db, *, principal_id, workspace_id: uuid.UUID, role_slug: str) -> None:
    role = (await db.scalars(select(Role).where(Role.slug == role_slug))).one()
    db.add(
        WorkspaceMembership(
            workspace_id=workspace_id, principal_id=principal_id, role_id=role.id, status="active"
        )
    )
    await db.commit()


def _headers(workspace_id: uuid.UUID | str) -> dict[str, str]:
    return {WORKSPACE_HEADER: str(workspace_id)}


async def test_community_token_maps_only_to_default_owner_membership(db, api) -> None:
    await _seed(db)

    response = await api.get("/api/v1/probe/context")
    assert response.status_code == 200
    body = response.json()
    assert body["workspace_id"] == str(DEFAULT_WORKSPACE_ID)
    assert body["principal_id"] == str(DEFAULT_PRINCIPAL_ID)

    # The owner grant is real: capability probe passes without a selector.
    response = await api.get("/api/v1/probe/send-queue")
    assert response.status_code == 200
    assert response.json()["workspace_id"] == str(DEFAULT_WORKSPACE_ID)


async def test_workspace_header_selects_owned_workspace(db, api) -> None:
    await _seed(db)
    ws_b = await _add_workspace(db, slug="tenant-b")
    await _add_membership(
        db, principal_id=DEFAULT_PRINCIPAL_ID, workspace_id=ws_b.id, role_slug="owner"
    )

    response = await api.get("/api/v1/probe/context", headers=_headers(ws_b.id))
    assert response.status_code == 200
    assert response.json()["workspace_id"] == str(ws_b.id)


async def test_unknown_malformed_and_foreign_workspaces_are_one_shaped_404(db, api) -> None:
    await _seed(db)
    foreign = await _add_workspace(db, slug="tenant-foreign")  # no membership for the owner

    cases = [uuid.uuid4(), "not-a-uuid", foreign.id]
    for selector in cases:
        response = await api.get("/api/v1/probe/context", headers=_headers(selector))
        assert response.status_code == 404, selector
        assert response.json()["detail"] == {
            "error": "workspace.not_found",
            "detail": "workspace not found",
        }, selector


async def test_suspended_membership_is_403(db, api) -> None:
    await _seed(db)
    ws_b = await _add_workspace(db, slug="tenant-suspended")
    await _add_membership(
        db, principal_id=DEFAULT_PRINCIPAL_ID, workspace_id=ws_b.id, role_slug="owner"
    )

    membership = (
        await db.scalars(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == ws_b.id,
                WorkspaceMembership.principal_id == DEFAULT_PRINCIPAL_ID,
            )
        )
    ).one()
    membership.status = "suspended"
    await db.commit()

    response = await api.get("/api/v1/probe/context", headers=_headers(ws_b.id))
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "authz.not_authorized"


async def test_capability_dependency_enforces_membership_state(db, api) -> None:
    await _seed(db)

    response = await api.get("/api/v1/probe/send-queue")
    assert response.status_code == 200

    membership = (
        await db.scalars(
            select(WorkspaceMembership).where(
                WorkspaceMembership.principal_id == DEFAULT_PRINCIPAL_ID
            )
        )
    ).one()
    membership.status = "suspended"
    await db.commit()

    response = await api.get("/api/v1/probe/send-queue")
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "authz.not_authorized"


async def test_scoped_listing_follows_selected_workspace(db, api) -> None:
    """End-to-end: the dependency's context scopes real route behavior (operations)."""
    await _seed(db)
    ws_b = await _add_workspace(db, slug="tenant-scoped")
    await _add_membership(
        db, principal_id=DEFAULT_PRINCIPAL_ID, workspace_id=ws_b.id, role_slug="owner"
    )

    # One operation per workspace, created through the scoped service.
    for context_ws, key in ((DEFAULT_WORKSPACE_ID, "op-default"), (ws_b.id, "op-b")):
        context = tenancy.WorkspaceContext(
            principal_id=DEFAULT_PRINCIPAL_ID,
            workspace_id=context_ws,
            organization_id=(await db.get(Workspace, context_ws)).organization_id,
            role_slug="owner",
        )
        await operation_service.create_operation(
            db, context, op_type="campaign.prepare", idempotency_key=key
        )
    await db.commit()

    default_listing = await api.get("/api/v1/operations")
    assert default_listing.status_code == 200
    keys_default = {item["id"] for item in default_listing.json()["items"]}
    assert len(keys_default) == 1

    scoped_listing = await api.get("/api/v1/operations", headers=_headers(ws_b.id))
    assert scoped_listing.status_code == 200
    keys_b = {item["id"] for item in scoped_listing.json()["items"]}
    assert len(keys_b) == 1
    assert keys_default.isdisjoint(keys_b)  # no cross-workspace visibility

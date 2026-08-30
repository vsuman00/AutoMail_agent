"""Settings JSON API (`/api/v1/settings*`) — status, live Gmail/Sheets verify, and
sheet-link registration. Mirrors ui_settings for the Next.js control plane.

OAuth initiation/callback are intentionally left to the HTML flow (they need a
browser redirect + state cookie); the Next.js page posts to those unauthenticated
endpoints so the consent round-trip works in staging.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import ContextDep, require_capability
from app.api.routes.ui import Db
from app.core.crypto import get_fernet, get_pepper
from app.services import integrations, sending_identity_service
from app.services.integrations import IntegrationError
from app.services.sending_identity_service import SendingIdentityError
from app.services.tenancy import WorkspaceContext
from app.sync.google_sheets import extract_spreadsheet_id

router = APIRouter(tags=["api-v1-settings"])


class SheetVerifyBody(BaseModel):
    link: str
    sheet_tab: str = "Sheet1"


class SheetSetBody(BaseModel):
    link: str
    sheet_tab: str = "Sheet1"
    title: str = ""
    header_map: str = ""
    verify_link: bool = True


class SendingIdentityBody(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=200)
    physical_postal_address: str = Field(min_length=1, max_length=1000)


SettingsManageDep = Annotated[WorkspaceContext, Depends(require_capability("settings.manage"))]


def _detail(exc: IntegrationError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/settings")
async def get_settings(request: Request, db: Db, context: ContextDep) -> dict[str, Any]:
    status = await integrations.settings_status(db, request.app.state.settings)
    status["sending_identities"] = await sending_identity_service.list_identities(
        db,
        context=context,
        fernet=get_fernet(env=request.app.state.settings.env),
        settings=request.app.state.settings,
    )
    return status


def _identity_error(exc: SendingIdentityError) -> HTTPException:
    code = str(exc)
    if code == "sending_identity_not_found":
        status = 404
    elif code.endswith("exists"):
        status = 409
    else:
        status = 400
    return HTTPException(status_code=status, detail=code)


@router.post("/settings/sending-identities", status_code=201)
async def create_sending_identity(
    request: Request, db: Db, context: SettingsManageDep, body: SendingIdentityBody
) -> dict[str, Any]:
    try:
        identity = await sending_identity_service.create_identity(
            db,
            context=context,
            settings=request.app.state.settings,
            fernet=get_fernet(env=request.app.state.settings.env),
            pepper=get_pepper(env=request.app.state.settings.env),
            email=body.email,
            display_name=body.display_name,
            physical_postal_address=body.physical_postal_address,
        )
    except SendingIdentityError as exc:
        await db.rollback()
        raise _identity_error(exc) from exc
    rows = await sending_identity_service.list_identities(
        db,
        context=context,
        fernet=get_fernet(env=request.app.state.settings.env),
        settings=request.app.state.settings,
    )
    return next(row for row in rows if row["id"] == str(identity.id))


@router.patch("/settings/sending-identities/{identity_id}")
async def update_sending_identity(
    request: Request,
    db: Db,
    context: SettingsManageDep,
    identity_id: uuid.UUID,
    body: SendingIdentityBody,
) -> dict[str, Any]:
    try:
        identity = await sending_identity_service.update_identity(
            db,
            identity_id=identity_id,
            context=context,
            settings=request.app.state.settings,
            fernet=get_fernet(env=request.app.state.settings.env),
            pepper=get_pepper(env=request.app.state.settings.env),
            email=body.email,
            display_name=body.display_name,
            physical_postal_address=body.physical_postal_address,
        )
    except SendingIdentityError as exc:
        await db.rollback()
        raise _identity_error(exc) from exc
    rows = await sending_identity_service.list_identities(
        db,
        context=context,
        fernet=get_fernet(env=request.app.state.settings.env),
        settings=request.app.state.settings,
    )
    return next(row for row in rows if row["id"] == str(identity.id))


@router.post("/settings/gmail/verify")
async def gmail_verify(request: Request, db: Db) -> dict[str, Any]:
    try:
        return await integrations.verify_gmail(
            db, request.app.state.settings, request.app.state.clock
        )
    except IntegrationError as exc:
        raise _detail(exc) from exc


@router.post("/settings/sheets/verify")
async def sheets_verify(request: Request, db: Db, body: SheetVerifyBody) -> dict[str, Any]:
    external_id = extract_spreadsheet_id(body.link)
    if not external_id:
        raise HTTPException(status_code=400, detail="invalid_sheet_link")
    try:
        return await integrations.verify_sheets(
            db, request.app.state.settings, external_id, body.sheet_tab
        )
    except IntegrationError as exc:
        raise _detail(exc) from exc


@router.post("/settings/sheet")
async def set_sheet(request: Request, db: Db, body: SheetSetBody) -> dict[str, Any]:
    try:
        return await integrations.set_sheet(
            db,
            request.app.state.settings,
            request.app.state.clock,
            body.link,
            body.sheet_tab,
            body.title,
            body.header_map,
            validate=body.verify_link,
        )
    except IntegrationError as exc:
        raise _detail(exc) from exc

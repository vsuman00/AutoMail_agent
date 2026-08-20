"""Settings JSON API (`/api/v1/settings*`) — status, live Gmail/Sheets verify, and
sheet-link registration. Mirrors ui_settings for the Next.js control plane.

OAuth initiation/callback are intentionally left to the HTML flow (they need a
browser redirect + state cookie); the Next.js page posts to those unauthenticated
endpoints so the consent round-trip works in staging.
"""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.api.routes.ui import Db
from app.services import integrations
from app.services.integrations import IntegrationError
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


def _detail(exc: IntegrationError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/settings")
async def get_settings(request: Request, db: Db) -> dict[str, Any]:
    return await integrations.settings_status(db, request.app.state.settings)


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

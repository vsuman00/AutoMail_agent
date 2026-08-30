"""Settings / Integrations UI (Jinja + HTMX) — connect, change and verify the
Gmail (sending) account and the Google Sheet (data) directly from the UI, with no
`make gmail-auth` / `make sheets-auth` and no worker needed for verification.

OAuth uses the app-hosted authorization-code flow: POST connect sets a signed
state cookie and 307s to Google; the callback exchanges the code, writes the
refresh token to Keychain, and redirects back here. Every Gmail/Sheets connect
forces a fresh Google consent (the user's requirement).
"""

import uuid
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.api.dependencies import ContextDep, require_capability
from app.api.routes.ui import Db, render
from app.core.crypto import get_fernet, get_pepper, resolve_master_key
from app.core.oauth import STATE_TTL_SECONDS, unsign_state
from app.services import integrations, sending_identity_service
from app.services.integrations import IntegrationError
from app.services.sending_identity_service import SendingIdentityError
from app.services.tenancy import WorkspaceContext
from app.sync.google_sheets import extract_spreadsheet_id

router = APIRouter(tags=["ui-settings"])

STATE_COOKIE = "automail_oauth_state"
SettingsManageDep = Annotated[WorkspaceContext, Depends(require_capability("settings.manage"))]


def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _back(path: str, **params: str) -> RedirectResponse:
    qs = urlencode(params)
    return RedirectResponse(f"{path}?{qs}" if qs else path, status_code=303)


def _cookie(resp: RedirectResponse, state_token: str, *, secure: bool) -> RedirectResponse:
    resp.set_cookie(
        STATE_COOKIE,
        state_token,
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
    )
    return resp


def _secure_oauth_cookie(request: Request) -> bool:
    return not (
        request.url.scheme == "http" and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
    )


def _oauth_error(exc: IntegrationError) -> str:
    code = str(exc).split(":", 1)[0]
    if code in {"invalid_or_expired_auth_state", "no_refresh_token"}:
        return code
    return "oauth_exchange_failed"


def _safe_return(path: str | None) -> str | None:
    """Allow the OAuth round-trip to land back on the calling control plane. Only
    loopback hosts are accepted — never an arbitrary external URL (no open redirect)."""
    if not path:
        return None
    if path.startswith("http://localhost") or path.startswith("http://127.0.0.1"):
        return path
    if path.startswith("/") and not path.startswith("//"):
        return path
    return None


@router.get("/ui/settings", response_class=HTMLResponse)
async def settings_page(request: Request, db: Db, context: ContextDep) -> HTMLResponse:
    status = await integrations.settings_status(db, request.app.state.settings)
    status["sending_identities"] = await sending_identity_service.list_identities(
        db,
        context=context,
        fernet=get_fernet(env=request.app.state.settings.env),
        settings=request.app.state.settings,
    )
    return render(request, "settings.html", {"status": status})


@router.post("/ui/settings/sending-identities")
async def create_sending_identity(
    request: Request,
    db: Db,
    context: SettingsManageDep,
    email: Annotated[str, Form()],
    display_name: Annotated[str, Form()],
    physical_postal_address: Annotated[str, Form()],
) -> RedirectResponse:
    try:
        await sending_identity_service.create_identity(
            db,
            context=context,
            settings=request.app.state.settings,
            fernet=get_fernet(env=request.app.state.settings.env),
            pepper=get_pepper(env=request.app.state.settings.env),
            email=email,
            display_name=display_name,
            physical_postal_address=physical_postal_address,
        )
    except SendingIdentityError as exc:
        await db.rollback()
        return _back("/ui/settings", error=str(exc))
    return _back("/ui/settings", ok="sending_identity_added")


@router.post("/ui/settings/sending-identities/{identity_id}")
async def update_sending_identity(
    request: Request,
    db: Db,
    context: SettingsManageDep,
    identity_id: uuid.UUID,
    email: Annotated[str, Form()],
    display_name: Annotated[str, Form()],
    physical_postal_address: Annotated[str, Form()],
) -> RedirectResponse:
    try:
        await sending_identity_service.update_identity(
            db,
            identity_id=identity_id,
            context=context,
            settings=request.app.state.settings,
            fernet=get_fernet(env=request.app.state.settings.env),
            pepper=get_pepper(env=request.app.state.settings.env),
            email=email,
            display_name=display_name,
            physical_postal_address=physical_postal_address,
        )
    except SendingIdentityError as exc:
        await db.rollback()
        return _back("/ui/settings", error=str(exc))
    return _back("/ui/settings", ok="sending_identity_updated")


@router.post("/ui/settings/gmail/connect")
async def gmail_connect(request: Request) -> RedirectResponse:
    return_path = request.query_params.get("return")
    state_token, url = integrations.gmail_connect(
        request.app.state.settings, _base(request), return_path=return_path
    )
    return _cookie(
        RedirectResponse(url, status_code=307),
        state_token,
        secure=_secure_oauth_cookie(request),
    )


@router.get("/ui/settings/gmail/oauth/redirect")
async def gmail_callback(
    request: Request, db: Db, code: str = "", state: str = ""
) -> RedirectResponse:
    token = request.cookies.get(STATE_COOKIE)
    if not token or not code or token != state:
        return _back("/ui/settings", error="invalid_or_expired_auth_state")
    try:
        info = await integrations.complete_gmail(
            db,
            request.app.state.settings,
            request.app.state.clock,
            _base(request),
            str(request.url),
            token,
        )
    except IntegrationError as exc:
        resp = _back("/ui/settings", error=_oauth_error(exc))
        resp.delete_cookie(STATE_COOKIE)
        return resp
    master = resolve_master_key(env=request.app.state.settings.env)
    _parsed = unsign_state(master, token)
    target = _safe_return(_parsed[1] if _parsed else None)
    if target:
        sep = "&" if "?" in target else "?"
        query = urlencode({"ok": "gmail_connected", "email": info.get("email", "")})
        resp = RedirectResponse(f"{target}{sep}{query}", status_code=303)
    else:
        resp = _back("/ui/settings", ok="gmail_connected", email=info.get("email", ""))
    resp.delete_cookie(STATE_COOKIE)
    return resp


@router.post("/ui/settings/sheets/connect")
async def sheets_connect(request: Request) -> RedirectResponse:
    return_path = request.query_params.get("return")
    state_token, url = integrations.sheets_connect(
        request.app.state.settings, _base(request), return_path=return_path
    )
    return _cookie(
        RedirectResponse(url, status_code=307),
        state_token,
        secure=_secure_oauth_cookie(request),
    )


@router.get("/ui/settings/google_sheets/oauth/redirect")
async def sheets_callback(
    request: Request, db: Db, code: str = "", state: str = ""
) -> RedirectResponse:
    token = request.cookies.get(STATE_COOKIE)
    if not token or not code or token != state:
        return _back("/ui/settings", error="invalid_or_expired_auth_state")
    try:
        await integrations.complete_sheets(
            db,
            request.app.state.settings,
            request.app.state.clock,
            _base(request),
            str(request.url),
            token,
        )
    except IntegrationError as exc:
        resp = _back("/ui/settings", error=_oauth_error(exc))
        resp.delete_cookie(STATE_COOKIE)
        return resp
    master = resolve_master_key(env=request.app.state.settings.env)
    _parsed = unsign_state(master, token)
    target = _safe_return(_parsed[1] if _parsed else None)
    if target:
        sep = "&" if "?" in target else "?"
        query = urlencode({"ok": "sheets_connected"})
        resp = RedirectResponse(f"{target}{sep}{query}", status_code=303)
    else:
        resp = _back("/ui/settings", ok="sheets_connected")
    resp.delete_cookie(STATE_COOKIE)
    return resp


@router.post("/ui/settings/gmail/verify")
async def gmail_verify(request: Request, db: Db) -> RedirectResponse:
    try:
        info = await integrations.verify_gmail(
            db, request.app.state.settings, request.app.state.clock
        )
    except IntegrationError as exc:
        return _back("/ui/settings", error=str(exc))
    return _back("/ui/settings", ok="gmail_verified", email=info.get("email", ""))


@router.post("/ui/settings/sheets/verify")
async def sheets_verify(request: Request, db: Db) -> RedirectResponse:
    body = await request.form()
    tab = str(body.get("sheet_tab", "Sheet1") or "Sheet1")
    external_id = extract_spreadsheet_id(str(body.get("link", "")))
    if not external_id:
        return _back("/ui/settings", error="invalid_sheet_link")
    try:
        info = await integrations.verify_sheets(db, request.app.state.settings, external_id, tab)
    except IntegrationError as exc:
        return _back("/ui/settings", error=str(exc))
    return _back("/ui/settings", ok="sheets_verified", title=info.get("title", ""))


@router.post("/ui/settings/sheet")
async def sheet_set(
    request: Request,
    db: Db,
    link: Annotated[str, Form()],
    sheet_tab: Annotated[str, Form()] = "Sheet1",
    title: Annotated[str, Form()] = "",
    header_map: Annotated[str, Form()] = "",
) -> RedirectResponse:
    try:
        info = await integrations.set_sheet(
            db,
            request.app.state.settings,
            request.app.state.clock,
            link,
            sheet_tab,
            title,
            header_map,
        )
    except IntegrationError as exc:
        return _back("/ui/settings", error=str(exc))
    return _back("/ui/settings", ok="sheet_registered", id=info.get("external_id", ""))

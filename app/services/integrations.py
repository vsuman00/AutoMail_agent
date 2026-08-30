"""Settings integration service (Phase): Gmail + Google Sheets connect / verify /
sheet-set, all callable from the UI. Replaces the CLI flows.

Credentials stay in the macOS Keychain (ADR-017); the DB rows store only the
Keychain item name plus a non-secret `account_email` + `last_verified_at` for the
UI. Verify calls the live Google APIs directly so no worker is required to check
a sheet id or the sending account.
"""

from typing import Any

import keyring
from googleapiclient.errors import HttpError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.ui_sync import DEFAULT_DIRECTION_MATRIX, parse_header_map
from app.core.clock import Clock
from app.core.config import Settings
from app.core.crypto import get_fernet, resolve_master_key
from app.core.oauth import (
    GMAIL,
    SHEETS,
    authorization_url,
    build_flow,
    exchange,
    make_state,
    unsign_state,
)
from app.db.models import (
    ProviderConnection,
    SpreadsheetConnection,
    SpreadsheetDocument,
    UserAccount,
)
from app.domain import audit
from app.providers.base import provider_capabilities_for_kind
from app.providers.factory import CLIENT_SECRET_PATH, KEYRING_GMAIL_ITEM
from app.providers.gmail_api import GMAIL_SCOPES, GoogleApiTransport
from app.services import sending_identity_service
from app.sync.google_sheets import (
    KEYRING_SHEETS_ITEM,
    SHEETS_SCOPES,
    GoogleSheetsTransport,
    extract_spreadsheet_id,
)

KEYRING_SERVICE = "automail"


class IntegrationError(RuntimeError):
    """User-facing integration failure (token missing/expired, bad id, etc.)."""


# ------------------------------------------------------------------ transports


def gmail_transport(settings: Settings) -> GoogleApiTransport:
    token = keyring.get_password(KEYRING_SERVICE, KEYRING_GMAIL_ITEM)
    if not token:
        raise IntegrationError("gmail_not_connected")
    return GoogleApiTransport(refresh_token=token, client_secret_path=CLIENT_SECRET_PATH)


def sheets_transport(settings: Settings) -> GoogleSheetsTransport:
    token = keyring.get_password(KEYRING_SERVICE, KEYRING_SHEETS_ITEM)
    if not token:
        raise IntegrationError("sheets_not_connected")
    return GoogleSheetsTransport(refresh_token=token, client_secret_path=CLIENT_SECRET_PATH)


def _sheets_verify_safe(settings: Settings, external_id: str, sheet_tab: str) -> dict[str, Any]:
    try:
        return sheets_transport(settings).verify(external_id, sheet_tab)
    except HttpError as exc:
        status = getattr(getattr(exc, "resp", None), "status", None)
        reason = getattr(exc, "reason", "") or str(exc)
        raise IntegrationError(f"sheets_unreachable:{status}:{reason}") from exc
    except Exception as exc:
        raise IntegrationError(f"sheets_error:{exc}") from exc


def _gmail_verify_safe(settings: Settings) -> dict[str, Any]:
    try:
        return gmail_transport(settings).verify()
    except HttpError as exc:
        status = getattr(getattr(exc, "resp", None), "status", None)
        reason = getattr(exc, "reason", "") or str(exc)
        raise IntegrationError(f"gmail_unreachable:{status}:{reason}") from exc
    except Exception as exc:
        raise IntegrationError(f"gmail_error:{exc}") from exc


# ------------------------------------------------------------------ db helpers


async def _owner_id(db: AsyncSession) -> Any:
    user = await db.scalar(select(UserAccount.id).limit(1))
    if user is None:
        raise IntegrationError("no_user_account")
    return user


async def _provider(
    db: AsyncSession, user_id: Any, provider: str, scopes: list[str], ref: str
) -> ProviderConnection:
    conn = await db.scalar(
        select(ProviderConnection).where(ProviderConnection.provider == provider)
    )
    if conn is None:
        conn = ProviderConnection(
            user_id=user_id,
            provider=provider,
            scopes=scopes,
            refresh_token_ref=ref,
        )
        db.add(conn)
        await db.flush()
    return conn


# ------------------------------------------------------------------ Gmail (send)


def gmail_connect(
    settings: Settings, base_url: str, *, return_path: str | None = None
) -> tuple[str, str]:
    """Returns (state_token, google_authorization_url)."""
    redirect_uri = f"{base_url}/ui/settings/gmail/oauth/redirect"
    master = resolve_master_key(env=settings.env)
    allow_insecure = settings.env == "dev"
    flow = build_flow(GMAIL, redirect_uri, allow_insecure_transport=allow_insecure)
    # Build the auth URL first — this generates the PKCE code_verifier on the flow.
    # We use a temporary state; the real HMAC-signed state (with verifier) replaces it.
    tmp_state = "tmp"
    url, code_verifier = authorization_url(flow, tmp_state, allow_insecure_transport=allow_insecure)
    # Now create the signed state with the code_verifier baked in.
    state_token = make_state(master, GMAIL, return_path=return_path, code_verifier=code_verifier)
    # Re-generate the URL with the real state token.
    url, _cv = authorization_url(flow, state_token, allow_insecure_transport=allow_insecure)
    return state_token, url


async def complete_gmail(
    db: AsyncSession,
    settings: Settings,
    clock: Clock,
    base_url: str,
    callback_url: str,
    state_token: str,
) -> dict[str, Any]:
    master = resolve_master_key(env=settings.env)
    parsed = unsign_state(master, state_token)
    if parsed is None or parsed[0] != GMAIL:
        raise IntegrationError("invalid_or_expired_auth_state")
    code_verifier = parsed[2]
    redirect_uri = f"{base_url}/ui/settings/gmail/oauth/redirect"
    allow_insecure = settings.env == "dev"
    flow = build_flow(GMAIL, redirect_uri, allow_insecure_transport=allow_insecure)
    creds = exchange(
        flow,
        callback_url,
        state_token,
        code_verifier=code_verifier,
        allow_insecure_transport=allow_insecure,
    )
    if not getattr(creds, "refresh_token", None):
        raise IntegrationError("no_refresh_token")
    keyring.set_password(KEYRING_SERVICE, KEYRING_GMAIL_ITEM, creds.refresh_token)

    user_id = await _owner_id(db)
    conn = await _provider(db, user_id, GMAIL, GMAIL_SCOPES, KEYRING_GMAIL_ITEM)
    info = _gmail_verify_safe(settings)
    if conn.history_id is None:  # first connect only: pin cursor, never import history
        conn.history_id = info["history_id"]
    conn.status = "valid"
    conn.account_email = info["email"]
    conn.last_verified_at = clock.now()
    await sending_identity_service.reconcile_gmail_identity_health(
        db, info["email"], fernet=get_fernet(env=settings.env)
    )
    await audit.record(
        db,
        actor="user:owner",
        action="integration.gmail_connected",
        entity_type="provider_connection",
        entity_id=conn.id,
        detail={"email": info["email"]},
    )
    await db.commit()
    return info


async def verify_gmail(db: AsyncSession, settings: Settings, clock: Clock) -> dict[str, Any]:
    info = _gmail_verify_safe(settings)  # 401/403 ⇒ token expired/revoked
    conn = await db.scalar(select(ProviderConnection).where(ProviderConnection.provider == GMAIL))
    if conn is not None:
        conn.status = "valid"
        conn.account_email = info["email"]
        conn.last_verified_at = clock.now()
        await sending_identity_service.reconcile_gmail_identity_health(
            db, info["email"], fernet=get_fernet(env=settings.env)
        )
        await db.flush()
        await db.commit()
    return {"ok": True, **info}


# ---------------------------------------------------------- Sheets (document)


def sheets_connect(
    settings: Settings, base_url: str, *, return_path: str | None = None
) -> tuple[str, str]:
    redirect_uri = f"{base_url}/ui/settings/google_sheets/oauth/redirect"
    master = resolve_master_key(env=settings.env)
    allow_insecure = settings.env == "dev"
    flow = build_flow(SHEETS, redirect_uri, allow_insecure_transport=allow_insecure)
    # Build the auth URL first — this generates the PKCE code_verifier on the flow.
    tmp_state = "tmp"
    url, code_verifier = authorization_url(flow, tmp_state, allow_insecure_transport=allow_insecure)
    # Now create the signed state with the code_verifier baked in.
    state_token = make_state(master, SHEETS, return_path=return_path, code_verifier=code_verifier)
    # Re-generate the URL with the real state token.
    url, _cv = authorization_url(flow, state_token, allow_insecure_transport=allow_insecure)
    return state_token, url


async def complete_sheets(
    db: AsyncSession,
    settings: Settings,
    clock: Clock,
    base_url: str,
    callback_url: str,
    state_token: str,
) -> dict[str, Any]:
    master = resolve_master_key(env=settings.env)
    parsed = unsign_state(master, state_token)
    if parsed is None or parsed[0] != SHEETS:
        raise IntegrationError("invalid_or_expired_auth_state")
    code_verifier = parsed[2]
    redirect_uri = f"{base_url}/ui/settings/google_sheets/oauth/redirect"
    allow_insecure = settings.env == "dev"
    flow = build_flow(SHEETS, redirect_uri, allow_insecure_transport=allow_insecure)
    creds = exchange(
        flow,
        callback_url,
        state_token,
        code_verifier=code_verifier,
        allow_insecure_transport=allow_insecure,
    )
    if not getattr(creds, "refresh_token", None):
        raise IntegrationError("no_refresh_token")
    keyring.set_password(KEYRING_SERVICE, KEYRING_SHEETS_ITEM, creds.refresh_token)

    user_id = await _owner_id(db)
    conn = await _provider(db, user_id, SHEETS, SHEETS_SCOPES, KEYRING_SHEETS_ITEM)
    conn.status = "valid"
    conn.last_verified_at = clock.now()
    sheet_conn = await db.scalar(
        select(SpreadsheetConnection).where(SpreadsheetConnection.user_id == user_id).limit(1)
    )
    if sheet_conn is None:
        sheet_conn = SpreadsheetConnection(
            user_id=user_id, provider=SHEETS, provider_connection_id=conn.id
        )
        db.add(sheet_conn)
        await db.flush()
    else:
        sheet_conn.status = "valid"
        sheet_conn.provider_connection_id = conn.id
    await audit.record(
        db,
        actor="user:owner",
        action="integration.sheets_connected",
        entity_type="provider_connection",
        entity_id=conn.id,
    )
    await db.commit()
    return {"ok": True}


async def verify_sheets(
    db: AsyncSession, settings: Settings, external_id: str, sheet_tab: str
) -> dict[str, Any]:
    info = _sheets_verify_safe(settings, external_id, sheet_tab)
    doc = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == external_id)
    )
    if doc is not None:
        doc.sheet_tab = sheet_tab
        await db.flush()
        await db.commit()
    return {"ok": True, **info}


async def set_sheet(
    db: AsyncSession,
    settings: Settings,
    clock: Clock,
    link: str,
    sheet_tab: str,
    title: str,
    header_map: str,
    *,
    validate: bool = True,
) -> dict[str, Any]:
    """Register the sheet link (parses id), attaching it for sync. When `validate`
    is true it live-verifies first and refuses a link the account can't reach."""
    external_id = extract_spreadsheet_id(link or "")
    if not external_id:
        raise IntegrationError("invalid_sheet_link")
    info: dict[str, Any] = {}
    if validate:
        info = _sheets_verify_safe(settings, external_id, sheet_tab)
        if not info.get("tab_found"):
            raise IntegrationError(
                f"sheet_tab_not_found: '{sheet_tab}' not in {info.get('tabs') or []}"
            )
    user_id = await _owner_id(db)
    conn = await _provider(db, user_id, SHEETS, SHEETS_SCOPES, KEYRING_SHEETS_ITEM)
    sheet_conn = await db.scalar(
        select(SpreadsheetConnection).where(SpreadsheetConnection.user_id == user_id).limit(1)
    )
    if sheet_conn is None:
        sheet_conn = SpreadsheetConnection(
            user_id=user_id, provider=SHEETS, provider_connection_id=conn.id
        )
        db.add(sheet_conn)
        await db.flush()
    else:
        sheet_conn.provider_connection_id = conn.id
        sheet_conn.status = "valid"

    doc = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == external_id)
    )
    already = doc is not None
    if doc is None:
        doc = SpreadsheetDocument(
            user_id=user_id,
            connection_id=sheet_conn.id,
            external_id=external_id,
            title=(title.strip() or info.get("title") or external_id),
            sheet_tab=sheet_tab.strip() or "Sheet1",
            header_map=parse_header_map(header_map),
            direction_matrix=dict(DEFAULT_DIRECTION_MATRIX),
        )
        db.add(doc)
        await db.flush()
    else:
        # Re-registration of the same link = "change the sheet" story: apply the
        # new tab/title/header map. Prior row-mappings keep pointing at the same
        # external_id and re-bind on the next sync.
        doc.sheet_tab = sheet_tab.strip() or doc.sheet_tab or "Sheet1"
        if title.strip():
            doc.title = title.strip()
        if header_map.strip():
            doc.header_map = parse_header_map(header_map)
        doc.connection_id = sheet_conn.id
    await audit.record(
        db,
        actor="user:owner",
        action="spreadsheet.registered",
        entity_type="spreadsheet_document",
        entity_id=doc.id,
        detail={"external_id": external_id, "sheet_tab": doc.sheet_tab, "already": already},
    )
    await db.commit()
    return {"ok": True, "already_registered": already, "external_id": external_id, **info}


# ------------------------------------------------------------------ status


async def settings_status(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    gmail = await db.scalar(select(ProviderConnection).where(ProviderConnection.provider == GMAIL))
    sheets_con = await db.scalar(
        select(ProviderConnection).where(ProviderConnection.provider == SHEETS)
    )
    doc = await db.scalar(
        select(SpreadsheetDocument).order_by(SpreadsheetDocument.created_at.desc()).limit(1)
    )
    return {
        "env": settings.env,
        "provider_kind": settings.provider_kind,
        "sheets_kind": settings.sheets_kind,
        "sending_enabled": settings.sending_enabled,
        "provider_capabilities": provider_capabilities_for_kind(settings.provider_kind).as_dict(),
        # a real adapter is active only outside dev (config asserts dev stays fake)
        "gmail_active": settings.provider_kind == GMAIL,
        "sheets_active": settings.sheets_kind == "google",
        "gmail": {
            "connected": gmail is not None
            and keyring.get_password(KEYRING_SERVICE, KEYRING_GMAIL_ITEM) is not None,
            "status": (gmail.status if gmail is not None else None),
            "account_email": (gmail.account_email if gmail is not None else None),
            "last_verified_at": (
                gmail.last_verified_at.isoformat() if gmail and gmail.last_verified_at else None
            ),
            "history_id": (gmail.history_id if gmail is not None else None),
        },
        "sheets": {
            "connected": sheets_con is not None
            and keyring.get_password(KEYRING_SERVICE, KEYRING_SHEETS_ITEM) is not None,
            "status": (sheets_con.status if sheets_con is not None else None),
            "document": (
                {
                    "external_id": doc.external_id,
                    "sheet_tab": doc.sheet_tab,
                    "title": doc.title,
                    "sync_state": doc.sync_state,
                }
                if doc is not None
                else None
            ),
        },
    }

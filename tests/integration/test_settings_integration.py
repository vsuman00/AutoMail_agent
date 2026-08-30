"""Settings / Integrations integration tests (Settings phase, Phase D).

DB-backed paths with fake transports: connect/verify orchestration, sheet-link
registration, status mapping, and the full HTTP round-trip (consent redirect →
state cookie → callback) with the Google calls stubbed out. Requires Postgres
(test database) like the rest of the integration suite.
"""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.crypto import decrypt_str
from app.core.oauth import GMAIL, SHEETS, make_state
from app.db.models import (
    AuditEvent,
    ProviderConnection,
    SendingIdentity,
    SpreadsheetConnection,
    SpreadsheetDocument,
    UserAccount,
)
from app.services import integrations
from app.services.integrations import IntegrationError
from tests.integration.conftest import requires_db

pytestmark = [requires_db, pytest.mark.integration]

SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
SHEET_TAB = "Sheet1"
GMAIL_EMAIL = "owner@gmail.com"


class FakeGmailVerify:
    def __init__(self, email: str = GMAIL_EMAIL, history_id: str = "882") -> None:
        self._email = email
        self._history_id = history_id

    def verify(self) -> dict:
        return {"email": self._email, "history_id": self._history_id}


class FakeSheetsVerify:
    def __init__(self, *, tab_found: bool = True, titles: list[str] | None = None) -> None:
        self._tab_found = tab_found
        self._titles = titles or ["Sheet1", "Archive"]

    def verify(self, external_id: str, sheet_tab: str) -> dict:
        return {
            "title": "Recruiters",
            "tabs": self._titles,
            "tab_found": self._tab_found,
            "headers": ["email", "name", "company"],
            "row_count": "421",
            "document_revision": "13",
        }


class FakeCreds:
    refresh_token = "rt-abc-123"


async def _gmail_conn(db) -> ProviderConnection | None:
    return await db.scalar(select(ProviderConnection).where(ProviderConnection.provider == GMAIL))


async def _sheets_conn(db) -> ProviderConnection | None:
    return await db.scalar(select(ProviderConnection).where(ProviderConnection.provider == SHEETS))


# -------------------------------------------------------------------- status


async def test_status_reports_disconnected(db, base, settings: Settings) -> None:
    status = await integrations.settings_status(db, settings)
    assert status["env"] == "dev"
    assert status["gmail"]["connected"] is False
    assert status["sheets"]["connected"] is False
    assert status["sheets"]["document"] is None
    assert status["gmail"]["account_email"] is None
    assert status["sending_enabled"] is False
    assert status["provider_capabilities"] == {
        "provider": "fake",
        "supports_pdf_attachments": True,
        "attachment_modes": ["none", "attachment"],
    }


async def test_status_reflects_connected_state(db, base, settings: Settings, monkeypatch) -> None:
    import keyring

    monkeypatch.setattr(
        keyring, "get_password", lambda service, item: "rt" if "refresh-token" in item else None
    )
    user = base.user
    db.add(
        ProviderConnection(
            user_id=user.id,
            provider=GMAIL,
            scopes=[],
            refresh_token_ref="gmail-refresh-token",
            account_email=GMAIL_EMAIL,
            status="valid",
        )
    )
    await db.commit()
    status = await integrations.settings_status(db, settings)
    assert status["gmail"]["connected"] is True
    assert status["gmail"]["account_email"] == GMAIL_EMAIL


# ------------------------------------------------------ sending identities


async def test_create_and_update_sending_identity_from_settings(
    open_app: FastAPI, db, base, fernet, cleared_keyring
) -> None:
    async with await _client(open_app) as client:
        created = await client.post(
            "/api/v1/settings/sending-identities",
            json={
                "email": " Second.Sender@Example.org ",
                "display_name": "Second Sender",
                "physical_postal_address": "2 Main St, City, ST 12345",
            },
        )
        assert created.status_code == 201
        payload = created.json()
        assert payload["email"] == "second.sender@example.org"
        assert payload["health"] == "healthy"

        updated = await client.patch(
            f"/api/v1/settings/sending-identities/{payload['id']}",
            json={
                "email": "changed@example.org",
                "display_name": "Changed Sender",
                "physical_postal_address": "3 Main St, City, ST 12345",
            },
        )
        assert updated.status_code == 200
        assert updated.json()["email"] == "changed@example.org"

    identity = await db.get(SendingIdentity, payload["id"])
    assert identity is not None
    assert decrypt_str(fernet, identity.email_enc) == "changed@example.org"
    assert decrypt_str(fernet, identity.physical_postal_address_enc or "") == (
        "3 Main St, City, ST 12345"
    )
    event = await db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "sending_identity.updated",
            AuditEvent.entity_id == identity.id,
        )
    )
    assert event is not None


async def test_first_sending_identity_creates_owner_after_clean_database(
    open_app: FastAPI, db, fernet, cleared_keyring
) -> None:
    async with await _client(open_app) as client:
        response = await client.post(
            "/api/v1/settings/sending-identities",
            json={
                "email": "owner@example.org",
                "display_name": "Real Owner",
                "physical_postal_address": "4 Main St, City, ST 12345",
            },
        )
    assert response.status_code == 201
    user = await db.scalar(select(UserAccount))
    assert user is not None
    assert decrypt_str(fernet, user.email_enc) == "owner@example.org"


async def test_sending_identity_rejects_invalid_and_duplicate_email(
    open_app: FastAPI, db, base, cleared_keyring
) -> None:
    async with await _client(open_app) as client:
        invalid = await client.post(
            "/api/v1/settings/sending-identities",
            json={
                "email": "not-an-email",
                "display_name": "Sender",
                "physical_postal_address": "5 Main St",
            },
        )
        duplicate = await client.post(
            "/api/v1/settings/sending-identities",
            json={
                "email": "owner@x.com",
                "display_name": "Duplicate",
                "physical_postal_address": "5 Main St",
            },
        )
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == "invalid_email"
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "sending_identity_email_exists"


async def test_sending_identity_edit_does_not_clear_manual_halt(
    open_app: FastAPI, db, base, cleared_keyring
) -> None:
    base.identity.health = "halted"
    await db.commit()
    async with await _client(open_app) as client:
        response = await client.patch(
            f"/api/v1/settings/sending-identities/{base.identity.id}",
            json={
                "email": "owner@x.com",
                "display_name": "Updated Owner",
                "physical_postal_address": "6 Main St",
            },
        )
    assert response.status_code == 200
    await db.refresh(base.identity)
    assert base.identity.health == "halted"


# --------------------------------------------------------- sheet registration


async def test_set_sheet_registers_document_without_validation(
    db, base, settings: Settings
) -> None:
    info = await integrations.set_sheet(
        db,
        settings,
        base.clock,
        f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
        SHEET_TAB,
        title="Recruiters",
        header_map="email=A,name=B",
        validate=False,
    )
    assert info["ok"] is True and info["external_id"] == SHEET_ID
    assert info["already_registered"] is False

    doc = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == SHEET_ID)
    )
    assert doc is not None
    assert doc.sheet_tab == SHEET_TAB and doc.header_map == {"email": "A", "name": "B"}
    conn = await db.scalar(select(SpreadsheetConnection).order_by(SpreadsheetConnection.id.desc()))
    assert conn is not None and conn.provider == SHEETS

    history = await db.scalars(
        select(AuditEvent).where(
            AuditEvent.entity_type == "spreadsheet_document", AuditEvent.entity_id == doc.id
        )
    )
    assert any(e.action == "spreadsheet.registered" for e in history)

    again = await integrations.set_sheet(
        db, settings, base.clock, SHEET_ID, "Renamed", "", "", validate=False
    )
    assert again["already_registered"] is True
    await db.refresh(doc)
    assert doc.sheet_tab == "Renamed"


async def test_set_sheet_rejects_invalid_link(db, base, settings: Settings) -> None:
    with pytest.raises(IntegrationError, match="invalid_sheet_link"):
        await integrations.set_sheet(
            db, settings, base.clock, "https://nope.example/x", "Sheet1", "", "", validate=False
        )


async def test_set_sheet_validate_refuses_when_tab_missing(
    db, base, settings: Settings, monkeypatch
) -> None:
    monkeypatch.setattr(
        integrations, "sheets_transport", lambda s: FakeSheetsVerify(tab_found=False)
    )
    with pytest.raises(IntegrationError, match="sheet_tab_not_found"):
        await integrations.set_sheet(
            db, settings, base.clock, SHEET_ID, "Nope", "", "", validate=True
        )


async def test_set_sheet_validate_requires_connected_sheets(
    db, base, settings: Settings, monkeypatch
) -> None:
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *a, **kw: None)
    with pytest.raises(IntegrationError, match="sheets_not_connected"):
        await integrations.set_sheet(
            db, settings, base.clock, SHEET_ID, SHEET_TAB, "", "", validate=True
        )


# --------------------------------------------------------------- gmail verify


async def test_verify_gmail_live_check_updates_row(
    db, base, settings: Settings, monkeypatch
) -> None:
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *a, **kw: "rt")
    monkeypatch.setattr(integrations, "gmail_transport", lambda s: FakeGmailVerify())
    db.add(
        ProviderConnection(
            user_id=base.user.id,
            provider=GMAIL,
            scopes=[],
            refresh_token_ref="gmail-refresh-token",
            status="valid",
        )
    )
    await db.commit()
    out = await integrations.verify_gmail(db, settings, base.clock)
    assert out == {"ok": True, "email": GMAIL_EMAIL, "history_id": "882"}
    conn = await _gmail_conn(db)
    assert conn is not None
    assert conn.account_email == GMAIL_EMAIL and conn.last_verified_at is not None


async def test_verify_gmail_without_token_is_structured_error(
    db, base, settings: Settings, monkeypatch
) -> None:
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *a, **kw: None)
    with pytest.raises(IntegrationError, match="gmail_not_connected"):
        await integrations.verify_gmail(db, settings, base.clock)


# ------------------------------------------------------------ sheets verify


async def test_verify_sheets_updates_document_tab(
    db, base, settings: Settings, monkeypatch
) -> None:
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *a, **kw: "rt")
    monkeypatch.setattr(integrations, "sheets_transport", lambda s: FakeSheetsVerify())
    info = await integrations.set_sheet(
        db, settings, base.clock, SHEET_ID, SHEET_TAB, "", "", validate=False
    )
    assert info["ok"]

    out = await integrations.verify_sheets(db, settings, SHEET_ID, "Archive")
    assert out["ok"] is True and out["title"] == "Recruiters"
    assert out["tab_found"] is True and out["headers"] == ["email", "name", "company"]
    assert out["row_count"] == "421" and out["document_revision"] == "13"


# --------------------------------------------------------- gmail connect flow


async def test_complete_gmail_pins_cursor_once_and_preserves_on_reconnect(
    db, base, settings: Settings, monkeypatch, master_key: str
) -> None:
    import keyring

    written: dict[tuple, str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, i, v: written.update({(s, i): v}))
    monkeypatch.setattr(keyring, "get_password", lambda s, i: written.get((s, i)))
    monkeypatch.setattr(integrations, "exchange", lambda *a, **kw: FakeCreds())
    monkeypatch.setattr(
        integrations, "gmail_transport", lambda s: FakeGmailVerify(history_id="999")
    )
    state_token = make_state(master_key.encode(), GMAIL)

    out = await integrations.complete_gmail(
        db,
        settings,
        base.clock,
        "http://test",
        f"http://test/ui/settings/gmail/oauth/redirect?code=x&state={state_token}",
        state_token,
    )
    assert out["email"] == GMAIL_EMAIL
    conn = await _gmail_conn(db)
    assert conn is not None and conn.history_id == "999"
    assert conn.account_email == GMAIL_EMAIL and conn.last_verified_at is not None

    # Reconnect: same flow, but the history cursor must NOT move.
    new_email = "different@gmail.com"
    monkeypatch.setattr(
        integrations,
        "gmail_transport",
        lambda s: FakeGmailVerify(email=new_email, history_id="55555"),
    )
    state_token2 = make_state(master_key.encode(), GMAIL)
    await integrations.complete_gmail(
        db,
        settings,
        base.clock,
        "http://test",
        f"http://test/ui/settings/gmail/oauth/redirect?code=x&state={state_token2}",
        state_token2,
    )
    await db.refresh(conn)
    assert conn.history_id == "999"  # pinned: re-auth must never re-import old mail
    assert conn.account_email == new_email

    history = await db.scalars(
        select(AuditEvent).where(AuditEvent.entity_type == "provider_connection")
    )
    assert any(e.action == "integration.gmail_connected" for e in history)


async def test_complete_gmail_refuses_bad_state(
    db, base, settings: Settings, monkeypatch, master_key: str
) -> None:
    with pytest.raises(IntegrationError, match="invalid_or_expired_auth_state"):
        await integrations.complete_gmail(
            db, settings, base.clock, "http://test", "http://test/redirect?code=x", "forged-token"
        )


async def test_complete_sheets_creates_connection_rows(
    db, base, settings: Settings, monkeypatch, master_key: str
) -> None:
    import keyring

    written: dict[tuple, str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, i, v: written.update({(s, i): v}))
    monkeypatch.setattr(keyring, "get_password", lambda s, i: written.get((s, i)))
    monkeypatch.setattr(integrations, "exchange", lambda *a, **kw: FakeCreds())
    state_token = make_state(master_key.encode(), SHEETS)

    await integrations.complete_sheets(
        db,
        settings,
        base.clock,
        "http://test",
        f"http://test/redirect?code=x&state={state_token}",
        state_token,
    )
    conn = await _sheets_conn(db)
    assert conn is not None and conn.status == "valid"
    sheet_conn = await db.scalar(
        select(SpreadsheetConnection).where(SpreadsheetConnection.user_id == base.user.id)
    )
    assert sheet_conn is not None and sheet_conn.provider_connection_id == conn.id


# ------------------------------------------------------------ HTTP round-trip


@pytest.fixture
async def open_app(settings: Settings, db_factory) -> FastAPI:
    from app.main import create_app

    app = create_app(settings)
    app.state.session_factory = db_factory
    return app


@pytest.fixture
async def cleared_keyring(monkeypatch):
    import keyring

    storage: dict[tuple, str] = {}
    monkeypatch.setattr(keyring, "get_password", lambda s, i: storage.get((s, i)))
    monkeypatch.setattr(keyring, "set_password", lambda s, i, v: storage.update({(s, i): v}))
    return storage


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_settings_page_renders(open_app: FastAPI, db, base) -> None:
    async with await _client(open_app) as client:
        resp = await client.get("/ui/settings")
    assert resp.status_code == 200
    assert "Settings" in resp.text and "gmail" in resp.text.casefold()


async def test_connect_redirects_to_google_with_state_cookie(
    open_app: FastAPI, db, base, cleared_keyring, master_key: str
) -> None:
    async with await _client(open_app) as client:
        resp = await client.post("/ui/settings/gmail/connect", params={"return": "/ui/settings"})
    assert resp.status_code == 307
    assert resp.headers["location"].startswith("https://accounts.google.com/o/oauth2")
    cookie = resp.cookies.get("automail_oauth_state")
    assert cookie is not None and "." in cookie


async def test_callback_without_state_is_refused(
    open_app: FastAPI, db, base, cleared_keyring, master_key: str
) -> None:
    async with await _client(open_app) as client:
        resp = await client.get("/ui/settings/gmail/oauth/redirect", params={"code": "x"})
    assert resp.status_code == 303
    assert "error=invalid_or_expired_auth_state" in resp.headers["location"]


async def test_callback_completes_and_lands_back(
    open_app: FastAPI,
    db,
    base,
    cleared_keyring: dict,
    monkeypatch,
    master_key: str,
) -> None:
    monkeypatch.setattr(integrations, "exchange", lambda *a, **kw: FakeCreds())
    monkeypatch.setattr(integrations, "gmail_transport", lambda s: FakeGmailVerify())
    async with await _client(open_app) as client:
        start = await client.post("/ui/settings/gmail/connect", params={"return": "/ui/settings"})
        cookie = start.cookies.get("automail_oauth_state")
        assert cookie is not None

        # Fresh cookie on a new client (no cookies carried) — the happy path.
        client2 = AsyncClient(
            transport=ASGITransport(app=open_app),
            base_url="http://test",
            cookies={"automail_oauth_state": cookie},
        )
        resp = await client2.get(
            f"/ui/settings/gmail/oauth/redirect?code=abc&state={cookie}", follow_redirects=False
        )
        await client2.aclose()
    assert resp.status_code == 303
    loc = resp.headers["location"]
    assert "/ui/settings" in loc and "ok=gmail_connected" in loc
    conn = await _gmail_conn(db)
    assert conn is not None and conn.account_email == GMAIL_EMAIL


async def test_connect_endpoint_is_token_free(
    open_app: FastAPI, db, base, cleared_keyring, master_key: str
) -> None:
    """The browser connects with no API token; the endpoint is designed for that."""
    async with await _client(open_app) as client:
        resp = await client.post("/ui/settings/sheets/connect")
    assert resp.status_code == 307
    assert resp.headers["location"].startswith("https://accounts.google.com/o/oauth2")


async def test_sheet_form_post_registers(
    open_app: FastAPI, db, base, cleared_keyring, monkeypatch
) -> None:
    monkeypatch.setattr(integrations, "sheets_transport", lambda s: FakeSheetsVerify())
    async with await _client(open_app) as client:
        resp = await client.post(
            "/ui/settings/sheet",
            data={
                "link": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
                "sheet_tab": SHEET_TAB,
            },
        )
    assert resp.status_code == 303
    assert "ok=sheet_registered" in resp.headers["location"]
    doc = await db.scalar(
        select(SpreadsheetDocument).where(SpreadsheetDocument.external_id == SHEET_ID)
    )
    assert doc is not None and doc.title == "Recruiters"  # title from live metadata

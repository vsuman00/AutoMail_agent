"""Settings / Integrations unit tests (Settings phase, Phase D):
signed OAuth state cookie, sheet-link parsing, safe redirect target, and the
live-verify error mapping. DB-backed paths live in tests/integration/test_settings.py.
"""

import os
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
from googleapiclient.errors import HttpError

from app.core.oauth import (
    GMAIL,
    SHEETS,
    STATE_TTL_SECONDS,
    make_state,
    unsign_state,
)
from app.services import integrations
from app.services.integrations import IntegrationError
from app.sync.google_sheets import extract_spreadsheet_id

MASTER = b"k" * 32


def test_insecure_oauth_transport_is_dev_loopback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.oauth import _oauth_transport

    monkeypatch.delenv("OAUTHLIB_INSECURE_TRANSPORT", raising=False)
    with _oauth_transport("http://localhost:8000/callback", allow_insecure=True):
        assert os.environ["OAUTHLIB_INSECURE_TRANSPORT"] == "1"
    assert "OAUTHLIB_INSECURE_TRANSPORT" not in os.environ

    with _oauth_transport("http://localhost:8000/callback", allow_insecure=False):
        assert "OAUTHLIB_INSECURE_TRANSPORT" not in os.environ


def test_oauth_cookie_and_errors_are_safe() -> None:
    from fastapi import Request
    from starlette.responses import RedirectResponse

    from app.api.routes.ui_settings import _cookie, _oauth_error, _secure_oauth_cookie

    assert _oauth_error(IntegrationError("gmail_error:provider secret")) == "oauth_exchange_failed"
    assert _oauth_error(IntegrationError("no_refresh_token:details")) == "no_refresh_token"
    assert _oauth_error(IntegrationError("invalid_or_expired_auth_state")) == (
        "invalid_or_expired_auth_state"
    )

    def request_for(url: str) -> Request:
        parsed = urlparse(url)
        return Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/",
                "headers": [],
                "scheme": parsed.scheme,
                "server": (parsed.hostname, parsed.port or 80),
                "client": ("127.0.0.1", 1234),
                "root_path": "",
            }
        )

    assert _secure_oauth_cookie(request_for("http://localhost/")) is False
    assert _secure_oauth_cookie(request_for("https://localhost/")) is True
    assert _secure_oauth_cookie(request_for("http://automail.example/")) is True

    response = _cookie(RedirectResponse("https://accounts.google.com"), "state", secure=True)
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" in cookie


# ------------------------------------------------------------ state cookie


def test_state_roundtrip_carries_provider_and_return_path() -> None:
    token = make_state(MASTER, GMAIL, return_path="/ui/settings")
    assert unsign_state(MASTER, token) == (GMAIL, "/ui/settings", None)
    token = make_state(MASTER, SHEETS)
    assert unsign_state(MASTER, token) == (SHEETS, None, None)


def test_state_roundtrip_is_randomized() -> None:
    assert make_state(MASTER, GMAIL) != make_state(MASTER, GMAIL)


def test_state_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unknown oauth provider"):
        make_state(MASTER, "dropbox")
    assert unsign_state(MASTER, make_state(MASTER, GMAIL))  # sanity


def test_state_tampering_is_refused() -> None:
    token = make_state(MASTER, GMAIL)
    wrong_key = MASTER[:-1] + b"x"
    assert unsign_state(wrong_key, token) is None  # wrong master key
    head, sep, tail = token.partition(".")
    flipped = (head[:10] + ("A" if head[10] != "A" else "B") + head[11:]) + sep + tail
    assert unsign_state(MASTER, flipped) is None  # payload bit flip
    assert unsign_state(MASTER, "garbage") is None
    assert unsign_state(MASTER, "no.dots.in.sig") is None  # junk segments
    assert unsign_state(MASTER, "") is None


def test_state_expires_after_ttl() -> None:
    token = make_state(MASTER, GMAIL, now=1_700_000_000.0)
    assert unsign_state(MASTER, token, now=1_700_000_000.0) == (GMAIL, None, None)
    assert unsign_state(MASTER, token, now=1_700_000_000.0 + STATE_TTL_SECONDS + 1) is None


def test_state_future_clock_is_refused() -> None:
    token = make_state(MASTER, GMAIL, now=1_700_000_000.0)
    assert unsign_state(MASTER, token, now=1_700_000_000.0 - 120) is None


# ------------------------------------------------------------ link parser


def test_extract_id_from_url_variants() -> None:
    base = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_9/edit"
    assert extract_spreadsheet_id(base) == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    assert extract_spreadsheet_id(base + "#gid=0") == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    assert (
        extract_spreadsheet_id(
            "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_9/copy"
        )
        == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    )
    assert (
        extract_spreadsheet_id(
            "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_9/htmlview"
        )
        == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    )


def test_extract_id_accepts_bare_id() -> None:
    assert (
        extract_spreadsheet_id("1AbCdEfGhIjKlMnOpQrStUvWxYz_9") == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    )
    assert (
        extract_spreadsheet_id(" 1AbCdEfGhIjKlMnOpQrStUvWxYz_9 ") == "1AbCdEfGhIjKlMnOpQrStUvWxYz_9"
    )


def test_extract_id_rejects_garbage() -> None:
    for junk in ("", "   ", "https://example.com/not-a-sheet", "spreadsheets/d/", "../etc/passwd"):
        assert extract_spreadsheet_id(junk) is None


# ------------------------------------------------------ safe redirect target


def test_safe_return_only_loopback_or_relative() -> None:
    from app.api.routes.ui_settings import _safe_return

    assert _safe_return("http://localhost:3000/settings") == "http://localhost:3000/settings"
    assert _safe_return("http://127.0.0.1:3000/settings") == "http://127.0.0.1:3000/settings"
    assert _safe_return("/ui/settings") == "/ui/settings"
    assert _safe_return("/") == "/"
    for hostile in (
        "https://evil.example/phish",
        "http://evil.example:3000/settings",
        "//evil.example",
        "https://localhost.evil.example/settings",
        "javascript:alert(1)",
    ):
        assert _safe_return(hostile) is None, hostile
    assert _safe_return(None) is None


# --------------------------------------------------------- verify error maps


class FakeTransport:
    """Transport whose checkout raises on demand — mirrors rich error reasons."""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def verify(self, *args, **kwargs):
        raise self._exc


def _http_401() -> HttpError:
    return HttpError(
        resp=SimpleNamespace(status=401, reason="Unauthorized"),
        content=b'"unauthorized"',
        uri="https://g",
    )


def _http_404() -> HttpError:
    return HttpError(
        resp=SimpleNamespace(status=404, reason="Not Found"),
        content=b"{}",
        uri="https://g",
    )


def test_gmail_verify_maps_http_401(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        integrations, "gmail_transport", lambda settings: FakeTransport(_http_401())
    )
    with pytest.raises(IntegrationError, match="gmail_unreachable:401"):
        integrations._gmail_verify_safe(SimpleNamespace())


def test_sheets_verify_maps_http_404_sheet_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        integrations, "sheets_transport", lambda settings: FakeTransport(_http_404())
    )
    with pytest.raises(IntegrationError, match="sheets_unreachable:404"):
        integrations._sheets_verify_safe(SimpleNamespace(), "sheet-1", "Sheet1")


def test_verify_maps_generic_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        integrations,
        "gmail_transport",
        lambda settings: FakeTransport(RuntimeError("no such host")),
    )
    with pytest.raises(IntegrationError, match="gmail_error"):
        integrations._gmail_verify_safe(SimpleNamespace())
    monkeypatch.setattr(
        integrations,
        "sheets_transport",
        lambda settings: FakeTransport(RuntimeError("quota")),
    )
    with pytest.raises(IntegrationError, match="sheets_error"):
        integrations._sheets_verify_safe(SimpleNamespace(), "sheet-1", "Sheet1")


def test_transports_raise_when_no_keychain_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """No token in Keychain ⇒ a clear IntegrationError, never a raw keyring raise."""
    import keyring

    monkeypatch.setattr(keyring, "get_password", lambda *a, **kw: None)
    from app.core.config import Settings

    with pytest.raises(IntegrationError, match="gmail_not_connected"):
        integrations.gmail_transport(Settings(env="dev"))
    with pytest.raises(IntegrationError, match="sheets_not_connected"):
        integrations.sheets_transport(Settings(env="dev"))

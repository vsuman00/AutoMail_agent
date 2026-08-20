"""API token custody + comparison (ARCH §22; plan Phase 6 security pass)."""

from app.core.config import Settings
from app.core.security import (
    PUBLIC_PATHS,
    extract_token,
    requires_auth,
    resolve_api_token,
    token_matches,
)

DEV = Settings(env="dev", llm_mode="off")


def test_keychain_token_wins_over_env() -> None:
    settings = Settings(env="dev", llm_mode="off", api_token="from-env")
    assert (
        resolve_api_token(settings, environ={}, keyring_get=lambda: "from-keychain")
        == "from-keychain"
    )


def test_env_is_the_fallback_when_keychain_is_empty() -> None:
    settings = Settings(env="dev", llm_mode="off", api_token="from-settings")
    assert resolve_api_token(settings, environ={}, keyring_get=lambda: None) == "from-settings"
    assert (
        resolve_api_token(DEV, environ={"AUTOMAIL_API_TOKEN": "from-env"}, keyring_get=lambda: None)
        == "from-env"
    )


def test_missing_token_resolves_empty() -> None:
    assert resolve_api_token(DEV, environ={}, keyring_get=lambda: None) == ""


def test_extract_token_supports_both_headers() -> None:
    assert extract_token({"x-automail-token": "abc"}) == "abc"
    assert extract_token({"authorization": "Bearer abc"}) == "abc"
    assert extract_token({"authorization": "bearer  abc  "}) == "abc"
    assert extract_token({"authorization": "Basic abc"}) is None
    assert extract_token({}) is None


def test_token_matches_is_strict() -> None:
    assert token_matches("secret", "secret") is True
    assert token_matches("secret", "secre") is False
    assert token_matches("secret", "secretx") is False
    assert token_matches("secret", None) is False
    assert token_matches("", "") is False  # unconfigured token never authenticates
    assert token_matches("", "anything") is False


def test_only_liveness_is_public() -> None:
    # The Settings OAuth connect/callback endpoints are exempt too: the browser
    # (and Google's redirect back) cannot attach the API token. They carry no
    # data and are gated by the HMAC-signed state cookie (app.core.oauth).
    assert PUBLIC_PATHS == frozenset(
        {
            "/api/healthz",
            "/ui/settings/gmail/connect",
            "/ui/settings/gmail/oauth/redirect",
            "/ui/settings/sheets/connect",
            "/ui/settings/google_sheets/oauth/redirect",
        }
    )
    for path in PUBLIC_PATHS:
        assert requires_auth(path) is False
    for path in ("/", "/ui/import", "/ui/ops", "/api/metrics", "/api/alerts", "/ui/controls"):
        assert requires_auth(path) is True

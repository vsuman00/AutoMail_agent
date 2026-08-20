"""Access control for the local control plane (ARCH §22; plan Phase 6 security pass).

Single local user, one API token. Custody mirrors the master key: the **Keychain is
the preferred home** (`automail/api-token`), with an env fallback for containers/CI.
Comparison is constant-time, and the token is read from either
`X-Automail-Token` or `Authorization: Bearer`.

Only liveness is exempt from auth so `launchd` can probe the process without a
secret; every other route — UI and API — requires the token whenever one is
configured, and non-dev environments must configure one (config assertions).
"""

import hmac
import os
from collections.abc import Callable, Mapping

from app.core.config import Settings

KEYRING_SERVICE = "automail"
KEYRING_API_TOKEN_ITEM = "api-token"
API_TOKEN_ENV = "AUTOMAIL_API_TOKEN"
TOKEN_HEADER = "x-automail-token"
BEARER_PREFIX = "bearer "

#: Unauthenticated paths. Keep this list empty of anything that reads or mutates data.
#: The OAuth connect/callback endpoints live here because the browser (and Google's
#: redirect) can't attach the API token; they are still gated by the HMAC-signed state
#: cookie (app.core.oauth) — a callback only completes with a valid cookie we issued.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/api/healthz",
        "/ui/settings/gmail/connect",
        "/ui/settings/gmail/oauth/redirect",
        "/ui/settings/sheets/connect",
        "/ui/settings/google_sheets/oauth/redirect",
    }
)


def _token_from_keyring() -> str | None:
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, KEYRING_API_TOKEN_ITEM)
    except Exception:  # keyring unavailable (CI/container) — fall back to env
        return None


def resolve_api_token(
    settings: Settings,
    *,
    environ: Mapping[str, str] = os.environ,
    keyring_get: Callable[[], str | None] = _token_from_keyring,
) -> str:
    """Keychain first, then settings/env. Empty string means "no token configured",
    which is only acceptable in dev (see `Settings.assert_environment_rules`)."""
    from_keyring = keyring_get()
    if from_keyring:
        return from_keyring
    return settings.api_token or environ.get(API_TOKEN_ENV, "")


def extract_token(headers: Mapping[str, str]) -> str | None:
    """Read the presented token from either supported header."""
    direct = headers.get(TOKEN_HEADER)
    if direct:
        return direct
    authorization = headers.get("authorization", "")
    if authorization.lower().startswith(BEARER_PREFIX):
        return authorization[len(BEARER_PREFIX) :].strip()
    return None


def token_matches(expected: str, presented: str | None) -> bool:
    """Constant-time comparison — never leak length/prefix through timing."""
    if not expected or not presented:
        return False
    return hmac.compare_digest(expected, presented)


def requires_auth(path: str) -> bool:
    return path not in PUBLIC_PATHS

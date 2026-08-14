"""Build the configured email provider (ADR-008/012, DECISIONS D23).

`fake` is the dev/test default. `gmail` requires the OAuth artifacts from
docs/SETUP_GUIDE.md + scripts/gmail_auth.py; missing pieces fail fast.
"""

import keyring

from app.core.config import Settings
from app.providers.base import EmailProvider, InboundProvider
from app.providers.fake import FakeProvider

KEYRING_GMAIL_ITEM = "gmail-refresh-token"
CLIENT_SECRET_PATH = "secrets/google_oauth_client.json"


def build_provider(settings: Settings) -> EmailProvider | InboundProvider:
    if settings.provider_kind == "fake":
        return FakeProvider()
    from app.providers.gmail import GmailProvider
    from app.providers.gmail_api import GoogleApiTransport

    token = keyring.get_password("automail", KEYRING_GMAIL_ITEM)
    if not token:
        raise RuntimeError("Gmail not connected — run scripts/gmail_auth.py first")
    return GmailProvider(
        GoogleApiTransport(refresh_token=token, client_secret_path=CLIENT_SECRET_PATH)
    )

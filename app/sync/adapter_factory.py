"""Sheet adapter selection (ADR-008 transport seam; DECISIONS D23 posture).

`fake` is the dev/test default. `google` mirrors the Gmail factory: the refresh
token lives in the macOS Keychain (written by scripts/sheets_auth.py); missing
pieces fail fast at worker startup, never mid-sync.
"""

import keyring

from app.core.config import Settings
from app.providers.factory import CLIENT_SECRET_PATH
from app.sync.base import SheetsAdapter
from app.sync.fake_sheets import FakeSheets

KEYRING_SERVICE = "automail"


def build_sheets_adapter(settings: Settings) -> SheetsAdapter:
    if settings.sheets_kind == "fake":
        return FakeSheets()
    from app.sync.google_sheets import (
        KEYRING_SHEETS_ITEM,
        GoogleSheetsAdapter,
        GoogleSheetsTransport,
    )

    token = keyring.get_password(KEYRING_SERVICE, KEYRING_SHEETS_ITEM)
    if not token:
        raise RuntimeError("Google Sheets not connected — run scripts/sheets_auth.py first")
    return GoogleSheetsAdapter(
        GoogleSheetsTransport(refresh_token=token, client_secret_path=CLIENT_SECRET_PATH)
    )

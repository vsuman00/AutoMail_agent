"""One-time Google Sheets OAuth flow (owner-run; see docs/SETUP_GUIDE.md).

- Opens the browser consent for scope spreadsheets (least privilege).
- Stores ONLY the refresh token in the macOS Keychain (automail/sheets-refresh-token).
- Upserts the spreadsheet_connection row (linked to the google_sheets
  provider_connection; status=valid).
"""

import asyncio
import sys

import keyring
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import ProviderConnection, SpreadsheetConnection, UserAccount
from app.db.session import make_engine, make_session_factory
from app.providers.factory import CLIENT_SECRET_PATH
from app.sync.adapter_factory import KEYRING_SERVICE
from app.sync.google_sheets import KEYRING_SHEETS_ITEM, SHEETS_SCOPES


def run_oauth() -> str:
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(
        CLIENT_SECRET_PATH,
        scopes=[f"https://www.googleapis.com/auth/{s}" for s in SHEETS_SCOPES],
    )
    creds = flow.run_local_server(port=8199, prompt="consent", access_type="offline")
    if not creds.refresh_token:
        print("error: Google did not return a refresh token — retry with prompt=consent")
        sys.exit(1)
    return creds.refresh_token


async def record(refresh_token: str) -> None:
    settings = get_settings()
    factory = make_session_factory(make_engine(settings))
    async with factory() as session:
        user = await session.scalar(select(UserAccount.id).limit(1))
        if user is None:
            print("error: no user_account — run scripts/seed_dev.py first")
            sys.exit(1)
        conn = await session.scalar(
            select(ProviderConnection).where(ProviderConnection.provider == "google_sheets")
        )
        if conn is None:
            conn = ProviderConnection(
                user_id=user,
                provider="google_sheets",
                scopes=SHEETS_SCOPES,
                refresh_token_ref=KEYRING_SHEETS_ITEM,
            )
            session.add(conn)
            await session.flush()
        conn.status = "valid"
        sheet_conn = await session.scalar(
            select(SpreadsheetConnection).where(SpreadsheetConnection.user_id == user).limit(1)
        )
        if sheet_conn is None:
            sheet_conn = SpreadsheetConnection(
                user_id=user,
                provider="google_sheets",
                provider_connection_id=conn.id,
            )
            session.add(sheet_conn)
        else:
            sheet_conn.status = "valid"
            sheet_conn.provider_connection_id = conn.id
        await session.commit()
    print("refresh token stored in Keychain (automail/sheets-refresh-token).")


def main() -> None:
    refresh_token = run_oauth()
    keyring.set_password(KEYRING_SERVICE, KEYRING_SHEETS_ITEM, refresh_token)
    asyncio.run(record(refresh_token))


if __name__ == "__main__":
    main()

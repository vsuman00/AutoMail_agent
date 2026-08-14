"""One-time Gmail OAuth flow (owner-run; see docs/SETUP_GUIDE.md).

- Opens the browser consent for scopes gmail.send + gmail.readonly (least privilege).
- Stores ONLY the refresh token in the macOS Keychain (automail/gmail-refresh-token).
- Upserts the provider_connection row (status=valid, cursor pinned to "now").
- Prints the Gmail address connected so you can verify the right account.
"""

import asyncio
import sys

import keyring
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import ProviderConnection, UserAccount
from app.db.session import make_engine, make_session_factory
from app.providers.factory import CLIENT_SECRET_PATH, KEYRING_GMAIL_ITEM
from app.providers.gmail_api import GMAIL_SCOPES


def run_oauth() -> tuple[str, str]:
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(
        CLIENT_SECRET_PATH,
        scopes=[f"https://www.googleapis.com/auth/{s}" for s in GMAIL_SCOPES],
    )
    creds = flow.run_local_server(port=8099, prompt="consent", access_type="offline")
    if not creds.refresh_token:
        print("error: Google did not return a refresh token — retry with prompt=consent")
        sys.exit(1)
    return creds.refresh_token, creds.token


async def record(refresh_token: str, access_token: str) -> None:
    # who did we connect? ask Gmail
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(token=access_token)
    profile = (
        build("gmail", "v1", credentials=creds, cache_discovery=False)
        .users()
        .getProfile(userId="me")
        .execute()
    )
    email = profile["emailAddress"]
    history_id = str(profile["historyId"])

    settings = get_settings()
    factory = make_session_factory(make_engine(settings))
    async with factory() as session:
        user = await session.scalar(select(UserAccount.id).limit(1))
        if user is None:
            print("error: no user_account — run scripts/seed_dev.py first")
            sys.exit(1)
        conn = await session.scalar(
            select(ProviderConnection).where(ProviderConnection.provider == "gmail")
        )
        if conn is None:
            conn = ProviderConnection(
                user_id=user,
                provider="gmail",
                scopes=GMAIL_SCOPES,
                refresh_token_ref=KEYRING_GMAIL_ITEM,
            )
            session.add(conn)
        conn.status = "valid"
        conn.history_id = history_id  # pin cursor at connect time — never import history
        await session.commit()
    print(f"connected Gmail account: {email}")
    print("refresh token stored in Keychain (automail/gmail-refresh-token); cursor pinned.")


def main() -> None:
    refresh_token, access_token = run_oauth()
    keyring.set_password("automail", KEYRING_GMAIL_ITEM, refresh_token)
    asyncio.run(record(refresh_token, access_token))


if __name__ == "__main__":
    main()

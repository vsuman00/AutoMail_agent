"""Real Google API transport (ADR-011/017). Imports google libraries lazily so
dev/test environments never need credentials — constructing this without the
OAuth artifacts fails fast with a clear message.

Tokens: refresh token lives in the macOS Keychain (item name stored on the
provider_connection row). Access tokens refresh in-memory only.
"""

import base64
from typing import Any

from app.providers.errors import CursorExpiredError

GMAIL_SCOPES = ["gmail.send", "gmail.readonly"]  # least privilege (ADR-011)


def _creds_from_keychain(refresh_token: str, client_secret_path: str) -> Any:
    import json

    from google.oauth2.credentials import Credentials

    with open(client_secret_path) as fh:
        secret = json.load(fh)["installed"]
    creds: Any = Credentials(  # type: ignore[no-untyped-call]  # google-auth has no stubs
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=secret["client_id"],
        client_secret=secret["client_secret"],
        scopes=[f"https://www.googleapis.com/auth/{s}" for s in GMAIL_SCOPES],
    )
    return creds


class GoogleApiTransport:
    """Implements GmailTransport against the live Gmail API."""

    def __init__(self, *, refresh_token: str, client_secret_path: str) -> None:
        from googleapiclient.discovery import build

        creds = _creds_from_keychain(refresh_token, client_secret_path)
        self._svc: Any = build("gmail", "v1", credentials=creds, cache_discovery=False)

    def verify(self) -> dict[str, Any]:
        """Live identity check (Settings UI). 401/403 ⇒ token expired/revoked."""
        profile = self._svc.users().getProfile(userId="me").execute()
        return {
            "email": str(profile.get("emailAddress", "")),
            "history_id": str(profile.get("historyId", "")),
        }

    def send_raw(self, raw: bytes, *, thread_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"raw": base64.urlsafe_b64encode(raw).decode()}
        if thread_id:
            body["threadId"] = thread_id  # keep follow-ups in the same thread
        resp: dict[str, Any] = self._svc.users().messages().send(userId="me", body=body).execute()
        return resp

    def get_profile_history_id(self) -> str:
        profile = self._svc.users().getProfile(userId="me").execute()
        return str(profile["historyId"])

    def list_history(self, start_history_id: str) -> dict[str, Any]:
        from googleapiclient.errors import HttpError

        messages: list[dict[str, Any]] = []
        seen: set[str] = set()
        page_token: str | None = None
        latest_history_id = str(start_history_id)
        try:
            while True:
                params: dict[str, Any] = {
                    "userId": "me",
                    "startHistoryId": start_history_id,
                    "historyTypes": ["messageAdded"],
                    "labelId": "INBOX",
                }
                if page_token:
                    params["pageToken"] = page_token
                resp = self._svc.users().history().list(**params).execute()
                latest_history_id = str(resp.get("historyId", latest_history_id))
                for record in resp.get("history", []):
                    for message in record.get("messages", []):
                        message_id = str(message.get("id", ""))
                        if message_id and message_id not in seen:
                            seen.add(message_id)
                            messages.append(message)
                page_token = resp.get("nextPageToken")
                if not page_token:
                    break
        except HttpError as exc:
            if exc.status_code == 404:
                raise CursorExpiredError(str(start_history_id)) from exc
            raise
        return {"messages": messages, "historyId": latest_history_id}

    def list_messages_since(self, after_epoch: int) -> tuple[list[str], str]:
        ids: list[str] = []
        seen: set[str] = set()
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "userId": "me",
                "q": f"in:inbox after:{after_epoch}",
                "maxResults": 100,
            }
            if page_token:
                params["pageToken"] = page_token
            resp = self._svc.users().messages().list(**params).execute()
            for message in resp.get("messages", []):
                message_id = str(message.get("id", ""))
                if message_id and message_id not in seen:
                    seen.add(message_id)
                    ids.append(message_id)
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids, self.get_profile_history_id()

    def get_message(self, message_id: str, *, full: bool) -> dict[str, Any]:
        if full:
            full_resp: dict[str, Any] = (
                self._svc.users().messages().get(userId="me", id=message_id, format="raw").execute()
            )
            return full_resp
        meta_resp: dict[str, Any] = (
            self._svc.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=[
                    "From",
                    "To",
                    "Subject",
                    "In-Reply-To",
                    "References",
                    "Message-ID",
                    "Content-Type",
                ],
            )
            .execute()
        )
        return meta_resp

    def search_sent(self, rfc_message_id: str) -> str | None:
        cleaned = rfc_message_id.strip("<>")
        resp = (
            self._svc.users()
            .messages()
            .list(userId="me", q=f"rfc822msgid:{cleaned} in:sent", maxResults=1)
            .execute()
        )
        messages = resp.get("messages", [])
        return messages[0]["id"] if messages else None

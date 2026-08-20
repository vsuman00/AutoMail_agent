"""Real Google Sheets transport (ARCH §18; ADR-011/017 patterns).

OAuth mirrors scripts/gmail_auth.py: the refresh token lives in the macOS
Keychain (item name stored on the provider_connection row, provider='google_sheets');
access tokens refresh in-memory. Scope: `spreadsheets` only (least privilege).

Writes are cell-scoped to the columns named in `header_map`; the adapter never
invents cells, and 429/quota errors are raised so the worker can back off
honoring retry-after (quota-aware, D16).
"""

import string
from typing import Any

from app.sync.base import HeaderMap, ReadResult, SheetRow, SheetUnavailableError, WriteResult

SHEETS_SCOPES = ["spreadsheets"]  # least privilege (SETUP_GUIDE §1)
KEYRING_SHEETS_ITEM = "sheets-refresh-token"


def extract_spreadsheet_id(text: str) -> str | None:
    """Pull the spreadsheet file id from a full Google Sheets URL (or pass a bare id
    straight through). Returns None when nothing looks like an id."""
    import re

    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", text)
    if m:
        return m.group(1)
    stripped = text.strip().strip("/")
    if stripped and all(c.isalnum() or c in "_-" for c in stripped):
        return stripped
    return None


_LETTERS = list(string.ascii_uppercase)


def _col_index(letter: str) -> int:
    """A=0, B=1, ... AA=26 ... for the fake's row list layout."""
    n = 0
    for ch in letter:
        n = n * 26 + (_LETTERS.index(ch.upper()) + 1)
    return n - 1


def _col_letter(index: int) -> str:
    out = ""
    i = index
    while True:
        out = _LETTERS[i % 26] + out
        i = i // 26 - 1
        if i < 0:
            break
    return out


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
        scopes=[f"https://www.googleapis.com/auth/{s}" for s in SHEETS_SCOPES],
    )
    return creds


class GoogleSheetsTransport:
    """Live Sheets API transport. Raises on 429/5xx so the worker backs off."""

    def __init__(self, *, refresh_token: str, client_secret_path: str) -> None:
        from googleapiclient.discovery import build

        creds = _creds_from_keychain(refresh_token, client_secret_path)
        self._svc: Any = build("sheets", "v4", credentials=creds, cache_discovery=False)

    def get_values(self, spreadsheet_id: str, tab: str) -> list[list[str]]:
        resp: dict[str, Any] = (
            self._svc.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=f"{tab}!A1:ZZ")
            .execute()
        )
        values: list[list[str]] = resp.get("values", [])
        return values

    def set_values(self, spreadsheet_id: str, tab: str, writes: list[tuple[str, str]]) -> None:
        """writes: list of (cell_range like "B5", value)."""
        data = [{"range": f"{tab}!{cell}", "values": [[value]]} for cell, value in writes]
        self._svc.spreadsheets().values().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"valueInputOption": "RAW", "data": data},
        ).execute()

    def get_revision(self, spreadsheet_id: str) -> str:
        meta: dict[str, Any] = (
            self._svc.spreadsheets()
            .get(spreadsheetId=spreadsheet_id, fields="properties,sheets.properties")
            .execute()
        )
        props = meta.get("properties", {})
        return str(props.get("version", "0")) or str(
            sum(
                int(s.get("properties", {}).get("gridProperties", {}).get("rowCount", 0))
                for s in meta.get("sheets", [])
            )
        )

    def verify(self, spreadsheet_id: str, tab: str) -> dict[str, Any]:
        """Live sheet check for the Settings UI (no worker needed). Validates the
        file id is reachable by the connected account and that the requested tab
        exists; returns a light metadata snapshot (never the full data set)."""
        from googleapiclient.errors import HttpError

        meta: dict[str, Any] = (
            self._svc.spreadsheets()
            .get(spreadsheetId=spreadsheet_id, fields="properties,sheets.properties")
            .execute()
        )
        title = str((meta.get("properties") or {}).get("title", ""))
        sheets = meta.get("sheets") or []
        titles = [str((s.get("properties") or {}).get("title", "")) for s in sheets]
        found = tab in titles or any(t.casefold() == tab.casefold() for t in titles)
        row_count = max(
            (
                int((s.get("properties") or {}).get("gridProperties", {}).get("rowCount", 0))
                for s in sheets
            ),
            default=0,
        )
        headers: list[str] = []
        try:
            vals = (
                self._svc.spreadsheets()
                .values()
                .get(spreadsheetId=spreadsheet_id, range=f"{tab}!A1:Z1")
                .execute()
            )
            first_row = (vals.get("values") or [[]])[0]
            headers = [str(v) for v in first_row]
        except HttpError:
            pass  # tab missing → tab_found already reflects that
        return {
            "title": title,
            "tabs": titles,
            "tab_found": found,
            "headers": headers,
            "row_count": str(row_count),
            "document_revision": self.get_revision(spreadsheet_id),
        }


class GoogleSheetsAdapter:
    """Adapter implementing the SheetsAdapter contract on GoogleSheetsTransport.

    The fake keeps per-row integer revisions; the live API only exposes a
    whole-document version, so we derive a pseudo-row-revision from the document
    version. Conflict detection therefore works at the document level and any
    external edit between our read and write surfaces as a quarantined conflict.
    """

    name = "google_sheets"

    def __init__(self, transport: GoogleSheetsTransport, *, tab_row_index: int = 0) -> None:
        self._t = transport
        self._tab_row_index = tab_row_index  # first column holding the stable row id

    async def read_rows(
        self, *, external_id: str, sheet_tab: str, header_map: HeaderMap
    ) -> ReadResult:
        values = self._t.get_values(external_id, sheet_tab)
        if not values:
            return ReadResult(rows=(), document_revision=self._t.get_revision(external_id))
        doc_rev = self._t.get_revision(external_id)
        id_idx = self._tab_row_index
        rows: list[SheetRow] = []
        for row_no, raw in enumerate(values):
            cells: dict[str, str] = {}
            ext = raw[id_idx] if id_idx < len(raw) else str(row_no + 1)
            for field, letter in header_map.items():
                idx = _col_index(letter)
                if idx < len(raw):
                    cells[field] = str(raw[idx])
            rows.append(SheetRow(external_row_id=str(ext), revision=doc_rev, cells=cells))
        return ReadResult(rows=tuple(rows), document_revision=doc_rev)

    async def write_cells(
        self,
        *,
        external_id: str,
        sheet_tab: str,
        external_row_id: str,
        cells: dict[str, str],
        expected_revision: str,
        header_map: HeaderMap,
    ) -> WriteResult:
        from googleapiclient.errors import HttpError

        current_rev = self._t.get_revision(external_id)
        if current_rev != expected_revision:
            return WriteResult(
                kind="conflict",
                error_class="version_mismatch",
                detail=f"doc revision moved: {expected_revision} -> {current_rev}",
            )
        # Locate the physical row number for this external row id.
        values = self._t.get_values(external_id, sheet_tab)
        row_no = None
        for i, raw in enumerate(values):
            if self._tab_row_index < len(raw) and str(raw[self._tab_row_index]) == external_row_id:
                row_no = i + 1  # 1-indexed for A1 ranges
                break
        if row_no is None:
            return WriteResult(kind="not_found", error_class="deleted_row")
        writes = [(f"{header_map[field]}{row_no}", value) for field, value in cells.items()]
        try:
            self._t.set_values(external_id, sheet_tab, writes)
        except HttpError as exc:
            status = getattr(exc.resp, "status", None)
            if status == 429:
                return WriteResult(kind="retryable", error_class="rate_limit", detail=str(exc))
            if status and 500 <= int(status) < 600:
                return WriteResult(kind="retryable", error_class="temporary_5xx", detail=str(exc))
            return WriteResult(kind="retryable", error_class="unknown", detail=str(exc))
        except Exception as exc:  # network / transient
            raise SheetUnavailableError(str(exc)) from exc
        new_rev = self._t.get_revision(external_id)
        return WriteResult(kind="written", new_revision=new_rev)

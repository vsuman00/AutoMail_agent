"""Fake Sheets adapter for dev + tests (mirrors providers/fake.py; ARCH §18).

Scripted failure modes:
- `outage=True` — every call raises `SheetUnavailableError` (sheet outage drill,
  Gate 5 criterion: nothing is lost, writes stay pending and flush later).
- deleting a row — `write_cells` returns `not_found` (deleted/moved row).
- `external_revise` — bumps the row's revision out-of-band, so the next write
  returns `conflict` (optimistic concurrency mismatch ⇒ quarantine).
"""

from collections.abc import Callable

from app.sync.base import HeaderMap, ReadResult, SheetRow, SheetUnavailableError, WriteResult

__all__ = ["FakeSheets", "SheetUnavailableError"]


class FakeSheets:
    name = "fake_sheets"

    def __init__(self) -> None:
        # external_id -> tab -> row_id -> {field: value} (semantic keys)
        self.sheets: dict[str, dict[str, dict[str, dict[str, str]]]] = {}
        self._revs: dict[str, dict[str, int]] = {}  # "id:tab" -> row_id -> revision
        self.outage = False
        self.calls: list[tuple[str, str]] = []  # ("read"|"write", row_id|"-")
        self.pre_write_hook: Callable[[str], None] | None = None
        self.header_maps_seen: list[HeaderMap] = []

    # ---- test scripting helpers ----
    def upsert_row(
        self,
        external_id: str,
        tab: str,
        row_id: str,
        cells: dict[str, str],
        *,
        revision: int | None = None,
    ) -> int:
        tab_map = self.sheets.setdefault(external_id, {}).setdefault(tab, {})
        tab_map[row_id] = dict(cells)
        revs = self._revs.setdefault(f"{external_id}:{tab}", {})
        new = revision if revision is not None else revs.get(row_id, 0) + 1
        revs[row_id] = new
        return new

    def delete_row(self, external_id: str, tab: str, row_id: str) -> None:
        self.sheets.get(external_id, {}).get(tab, {}).pop(row_id, None)

    def external_revise(self, external_id: str, tab: str, row_id: str) -> None:
        """Simulate a human editing the sheet behind the platform's back."""
        revs = self._revs.setdefault(f"{external_id}:{tab}", {})
        revs[row_id] = revs.get(row_id, 0) + 1

    def _doc_revision(self, external_id: str, tab: str) -> str:
        revs = self._revs.get(f"{external_id}:{tab}", {})
        rows = len(self.sheets.get(external_id, {}).get(tab, {}))
        return str(sum(revs.values()) + rows)

    # ---- adapter contract ----
    async def read_rows(
        self, *, external_id: str, sheet_tab: str, header_map: HeaderMap
    ) -> ReadResult:
        self.calls.append(("read", "-"))
        self.header_maps_seen.append(dict(header_map))
        if self.outage:
            raise SheetUnavailableError("scripted sheet outage")
        tab_map = self.sheets.get(external_id, {}).get(sheet_tab, {})
        revs = self._revs.get(f"{external_id}:{sheet_tab}", {})
        rows = tuple(
            SheetRow(external_row_id=rid, revision=str(revs.get(rid, 0)), cells=dict(cells))
            for rid, cells in sorted(tab_map.items())
        )
        return ReadResult(rows=rows, document_revision=self._doc_revision(external_id, sheet_tab))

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
        self.calls.append(("write", external_row_id))
        self.header_maps_seen.append(dict(header_map))
        if self.outage:
            raise SheetUnavailableError("scripted sheet outage")
        if self.pre_write_hook:
            self.pre_write_hook(external_row_id)
        tab_map = self.sheets.get(external_id, {}).get(sheet_tab, {})
        if external_row_id not in tab_map:
            return WriteResult(kind="not_found", error_class="deleted_row")
        revs = self._revs.setdefault(f"{external_id}:{sheet_tab}", {})
        current = revs.get(external_row_id, 0)
        if str(current) != expected_revision:
            return WriteResult(kind="conflict", error_class="version_mismatch")
        tab_map[external_row_id].update(cells)
        revs[external_row_id] = current + 1
        return WriteResult(kind="written", new_revision=str(current + 1))

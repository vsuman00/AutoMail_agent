"""Sheets adapter contracts (ARCH §18; ADR-008 transport seam).

The sync engine never sees the Sheets SDK and works purely in *semantic* field
space. Adapters project physical columns ↔ semantic fields using the document's
`header_map` (semantic field → column letter). Reads return stable external row
ids + a row revision token; writes are cell-scoped to platform-owned columns only.
"""

from dataclasses import dataclass, field
from typing import Protocol

HeaderMap = dict[str, str]  # semantic field -> column letter ("A", "B", ...)


class SheetUnavailableError(RuntimeError):
    """Sheet outage: the worker must keep platform state and retry later."""


@dataclass(frozen=True)
class SheetRow:
    """One sheet row. `cells` maps semantic field → raw value (already projected
    through header_map). `revision` is an opaque token that changes whenever the
    row's contents change — used for optimistic concurrency (D16/D17)."""

    external_row_id: str
    revision: str
    cells: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ReadResult:
    rows: tuple[SheetRow, ...]
    document_revision: str  # whole-sheet revision cursor


@dataclass(frozen=True)
class WriteResult:
    kind: str  # "written" | "conflict" | "retryable" | "not_found"
    new_revision: str | None = None
    error_class: str | None = None  # version_mismatch | deleted_row | rate_limit | …
    detail: str | None = None


class SheetsAdapter(Protocol):
    """Bidirectional spreadsheet transport (D16/D17). Reads return stable row ids;
    writes are cell-scoped. Both are revision-aware for optimistic concurrency."""

    name: str

    async def read_rows(
        self, *, external_id: str, sheet_tab: str, header_map: HeaderMap
    ) -> ReadResult: ...
    async def write_cells(
        self,
        *,
        external_id: str,
        sheet_tab: str,
        external_row_id: str,
        cells: dict[str, str],
        expected_revision: str,
        header_map: HeaderMap,
    ) -> WriteResult: ...

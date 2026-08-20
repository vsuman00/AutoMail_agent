"""Upload validation for contact imports (ARCH §22; plan Phase 6 security pass).

Uploads are the one place a local attacker (or a mis-click) can hand the platform
arbitrary bytes, so validation happens *before* parsing: size cap, extension
allowlist, declared MIME sanity, and a content sniff (CSV must be text; XLSX must
be a real zip container). Row caps are enforced by the import service.

Rejections are returned as reason codes so the UI and tests can assert on them
without string matching prose.
"""

from dataclasses import dataclass

CSV_SUFFIXES = (".csv",)
XLSX_SUFFIXES = (".xlsx",)
ZIP_MAGIC = b"PK\x03\x04"

CSV_CONTENT_TYPES = frozenset(
    {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel", ""}
)
XLSX_CONTENT_TYPES = frozenset(
    {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
        "application/octet-stream",
        "",
    }
)


class UploadRejected(ValueError):
    """Rejected upload. `reason` is a stable machine code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class UploadCheck:
    source_type: str  # "csv" | "xlsx"
    size_bytes: int


def validate_upload(
    *,
    filename: str,
    content: bytes,
    content_type: str | None = None,
    max_bytes: int,
) -> UploadCheck:
    """Validate an uploaded contact file, returning the parser to use."""
    name = (filename or "").strip()
    lowered = name.lower()
    declared = (content_type or "").split(";")[0].strip().lower()

    if not content:
        raise UploadRejected("empty_file")
    if len(content) > max_bytes:
        raise UploadRejected("file_too_large", f"{len(content)} > {max_bytes}")
    if "\x00" in name or "/" in name or "\\" in name:
        raise UploadRejected("unsafe_filename", name[:60])

    if lowered.endswith(XLSX_SUFFIXES):
        if declared not in XLSX_CONTENT_TYPES:
            raise UploadRejected("content_type_mismatch", declared)
        if not content.startswith(ZIP_MAGIC):
            raise UploadRejected("not_an_xlsx_container")
        return UploadCheck(source_type="xlsx", size_bytes=len(content))

    if lowered.endswith(CSV_SUFFIXES):
        if declared not in CSV_CONTENT_TYPES:
            raise UploadRejected("content_type_mismatch", declared)
        if b"\x00" in content:
            raise UploadRejected("binary_content")  # binary masquerading as CSV
        if content.startswith(ZIP_MAGIC):
            raise UploadRejected("binary_content", "zip container renamed to .csv")
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UploadRejected("invalid_encoding", "expected UTF-8") from exc
        return UploadCheck(source_type="csv", size_bytes=len(content))

    raise UploadRejected("unsupported_extension", lowered.rsplit(".", 1)[-1][:20])

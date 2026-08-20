"""Upload hardening (ARCH §22; plan Phase 6 security pass). Pure validation."""

import pytest

from app.core.uploads import UploadRejected, validate_upload

CSV = b"email,name\nrecruiter@acme.com,Jane Doe\n"
XLSX = b"PK\x03\x04" + b"\x00" * 64
LIMIT = 1024


def _check(**kwargs):  # type: ignore[no-untyped-def]
    defaults = {
        "filename": "contacts.csv",
        "content": CSV,
        "content_type": "text/csv",
        "max_bytes": LIMIT,
    }
    return validate_upload(**{**defaults, **kwargs})


def test_accepts_csv_and_xlsx() -> None:
    assert _check().source_type == "csv"
    assert _check(filename="Contacts.CSV").source_type == "csv"  # case-insensitive
    assert _check(filename="book.xlsx", content=XLSX, content_type="").source_type == "xlsx"
    sheet_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert _check(filename="b.xlsx", content=XLSX, content_type=sheet_mime).source_type == "xlsx"


def test_rejects_empty_and_oversized() -> None:
    with pytest.raises(UploadRejected) as empty:
        _check(content=b"")
    assert empty.value.reason == "empty_file"

    with pytest.raises(UploadRejected) as big:
        _check(content=b"a" * (LIMIT + 1))
    assert big.value.reason == "file_too_large"


def test_rejects_unsupported_extension_and_unsafe_names() -> None:
    with pytest.raises(UploadRejected) as ext:
        _check(filename="payload.exe", content_type="")
    assert ext.value.reason == "unsupported_extension"

    with pytest.raises(UploadRejected) as traversal:
        _check(filename="../../etc/passwd.csv")
    assert traversal.value.reason == "unsafe_filename"

    with pytest.raises(UploadRejected) as nul:
        _check(filename="contacts\x00.csv")
    assert nul.value.reason == "unsafe_filename"


def test_rejects_mime_mismatch() -> None:
    with pytest.raises(UploadRejected) as csv_mime:
        _check(content_type="application/x-msdownload")
    assert csv_mime.value.reason == "content_type_mismatch"

    with pytest.raises(UploadRejected) as xlsx_mime:
        _check(filename="b.xlsx", content=XLSX, content_type="text/html")
    assert xlsx_mime.value.reason == "content_type_mismatch"


def test_content_sniffing_catches_masquerading_files() -> None:
    """Extension and MIME are attacker-controlled; the bytes are checked too."""
    with pytest.raises(UploadRejected) as binary:
        _check(content=b"email,name\n\x00\x01\x02binary")
    assert binary.value.reason == "binary_content"

    with pytest.raises(UploadRejected) as zip_as_csv:
        _check(content=XLSX)
    assert zip_as_csv.value.reason == "binary_content"

    with pytest.raises(UploadRejected) as not_zip:
        _check(filename="b.xlsx", content=b"just text", content_type="")
    assert not_zip.value.reason == "not_an_xlsx_container"

    with pytest.raises(UploadRejected) as encoding:
        _check(content=b"email\n\xff\xfe\xfa")
    assert encoding.value.reason == "invalid_encoding"


def test_utf8_bom_is_accepted() -> None:
    assert _check(content=b"\xef\xbb\xbf" + CSV).source_type == "csv"

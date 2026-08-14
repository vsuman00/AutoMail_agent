import logging

from app.core.logging import PiiRedactionFilter, redact_text


def test_redact_email() -> None:
    assert "recruiter@example.com" not in redact_text("sending to recruiter@example.com now")


def test_redact_secret_kv() -> None:
    out = redact_text("refresh_token=abc123 status ok")
    assert "abc123" not in out
    assert "refresh_token=" in out


def test_redact_authorization_header() -> None:
    out = redact_text("authorization: Bearer leaked-value")
    assert "leaked-value" not in out


def test_filter_mutates_record() -> None:
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "mail %s token=%s", ("a@b.co", "xyz"), None
    )
    assert PiiRedactionFilter().filter(record) is True
    assert "a@b.co" not in record.getMessage()
    assert "xyz" not in record.getMessage()

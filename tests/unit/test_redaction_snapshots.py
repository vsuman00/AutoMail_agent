"""PII / secret redaction snapshots (ARCH §22; plan Phase 6 security pass).

The redaction filter is the last line of defense for logs, so its behavior is
pinned to a golden snapshot: if someone loosens a pattern, these fail. Each case
asserts both that the secret is gone and that the surrounding context survives
(redaction must stay debuggable).
"""

import json
import logging

from app.core.logging import (
    EMAIL_PLACEHOLDER,
    JsonFormatter,
    PiiRedactionFilter,
    redact_text,
)

# input → expected output. Kept literal on purpose: this is the snapshot.
SNAPSHOTS: list[tuple[str, str]] = [
    (
        "sending to recruiter@acme.com now",
        f"sending to {EMAIL_PLACEHOLDER} now",
    ),
    (
        "gate refused for jane.doe+tag@sub.acme.co.uk",
        f"gate refused for {EMAIL_PLACEHOLDER}",
    ),
    (
        "two addresses a@b.com and c@d.org",
        f"two addresses {EMAIL_PLACEHOLDER} and {EMAIL_PLACEHOLDER}",
    ),
    (
        "refresh_token=1//abc.DEF-ghi status=ok",
        "refresh_token=[redacted:secret] status=ok",
    ),
    (
        "authorization: Bearer ya29.a0ARrd",
        "authorization: [redacted:secret]",
    ),
    (
        'api_key: "sk-live-1234567890"',
        "api_key: [redacted:secret]",
    ),
    (
        "AUTOMAIL_MASTER_KEY=Zm9vYmFy",
        "AUTOMAIL_MASTER_KEY=[redacted:secret]",
    ),
    (
        "password = hunter2",
        "password = [redacted:secret]",
    ),
    (
        "queue lag 42s, no secrets here",
        "queue lag 42s, no secrets here",
    ),
    # Over-redaction is a bug too: operational identifiers must stay readable.
    (
        "idempotency_key=initial:9f3c status=done",
        "idempotency_key=initial:9f3c status=done",
    ),
    (
        "email_hash=ab12cd34 suppressed=true",
        "email_hash=ab12cd34 suppressed=true",
    ),
]


def test_redaction_snapshots() -> None:
    for raw, expected in SNAPSHOTS:
        assert redact_text(raw) == expected, raw


def test_no_snapshot_leaks_its_secret() -> None:
    """Belt and braces: the secret substrings must not survive redaction."""
    secrets = [
        "recruiter@acme.com",
        "1//abc.DEF-ghi",
        "ya29.a0ARrd",
        "sk-live-1234567890",
        "hunter2",
    ]
    joined = " ".join(redact_text(raw) for raw, _ in SNAPSHOTS)
    for secret in secrets:
        assert secret not in joined


def test_json_formatter_redacts_message_and_exception() -> None:
    formatter = JsonFormatter()
    formatter_filter = PiiRedactionFilter()
    try:
        raise RuntimeError("send failed for recruiter@acme.com with token=abc123")
    except RuntimeError as exc:
        record = logging.LogRecord(
            "automail",
            logging.ERROR,
            __file__,
            10,
            "failure while emailing recruiter@acme.com",
            (),
            (type(exc), exc, exc.__traceback__),
        )
    assert formatter_filter.filter(record) is True
    payload = json.loads(formatter.format(record))

    assert "recruiter@acme.com" not in payload["msg"]
    assert EMAIL_PLACEHOLDER in payload["msg"]
    assert "recruiter@acme.com" not in payload["exc"]
    assert "abc123" not in payload["exc"]
    assert payload["level"] == "ERROR" and payload["logger"] == "automail"


def test_filter_drops_args_after_interpolation() -> None:
    """Args are interpolated then cleared, so handlers cannot re-expand raw PII."""
    record = logging.LogRecord(
        "automail", logging.INFO, __file__, 1, "to=%s token=%s", ("a@b.co", "xyz"), None
    )
    assert PiiRedactionFilter().filter(record) is True
    assert record.args == ()
    assert "a@b.co" not in record.getMessage()
    assert "xyz" not in record.getMessage()

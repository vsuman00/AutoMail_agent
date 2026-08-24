import hashlib
from email import message_from_bytes

import pytest

from app.providers.base import ProviderAttachment, ProviderMessage
from app.providers.mime import build_mime

MSG = ProviderMessage(
    to="recruiter@acme.com",
    from_address="owner@x.com",
    from_name="The Owner",
    subject="Hello there",
    body="Line one\nÜnïcode line",
    rfc_message_id="<abc-123@automail.local>",
    list_unsubscribe_mailto="owner@x.com",
)


def test_mime_headers_roundtrip() -> None:
    parsed = message_from_bytes(build_mime(MSG))
    assert parsed["To"] == "recruiter@acme.com"
    assert parsed["Subject"] == "Hello there"
    assert parsed["Message-ID"] == "<abc-123@automail.local>"
    assert parsed["List-Unsubscribe"] == "<mailto:owner@x.com?subject=unsubscribe>"
    assert "The Owner" in str(parsed["From"])
    assert "owner@x.com" in str(parsed["From"])


def test_mime_body_unicode_preserved() -> None:
    parsed = message_from_bytes(build_mime(MSG))
    body = parsed.get_payload(decode=True).decode("utf-8")
    assert "Ünïcode line" in body


def test_mime_omits_unsubscribe_when_absent() -> None:
    bare = ProviderMessage(**{**MSG.__dict__, "list_unsubscribe_mailto": None})
    assert message_from_bytes(build_mime(bare))["List-Unsubscribe"] is None


def test_mime_carries_exact_pdf_attachment() -> None:
    content = b"%PDF-1.7\n%%EOF"
    message = ProviderMessage(
        **{
            **MSG.__dict__,
            "attachment": ProviderAttachment(
                filename="resume.pdf",
                content_type="application/pdf",
                content=content,
                sha256=hashlib.sha256(content).hexdigest(),
            ),
        }
    )
    parsed = message_from_bytes(build_mime(message))
    parts = [part for part in parsed.walk() if part.get_content_disposition() == "attachment"]
    assert len(parts) == 1
    assert parts[0].get_filename() == "resume.pdf"
    assert parts[0].get_payload(decode=True) == content


def test_mime_rejects_changed_attachment_bytes() -> None:
    with pytest.raises(ValueError, match="attachment_hash_mismatch"):
        build_mime(
            ProviderMessage(
                **{
                    **MSG.__dict__,
                    "attachment": ProviderAttachment(
                        filename="resume.pdf",
                        content_type="application/pdf",
                        content=b"changed",
                        sha256="0" * 64,
                    ),
                }
            )
        )

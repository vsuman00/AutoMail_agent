import pytest

from app.providers.base import (
    ProviderCapabilities,
    provider_capabilities_for_kind,
    require_pdf_attachment_capability,
)
from app.providers.fake import FakeProvider
from app.providers.gmail import GmailProvider


def test_adapters_publish_explicit_fail_closed_pdf_capability() -> None:
    assert FakeProvider.capabilities == provider_capabilities_for_kind("fake")
    assert GmailProvider.capabilities == provider_capabilities_for_kind("gmail")
    assert FakeProvider.capabilities.supports_pdf_attachments is False
    assert GmailProvider.capabilities.supports_pdf_attachments is False


def test_unsupported_attachment_capability_is_rejected() -> None:
    with pytest.raises(ValueError, match="does not support PDF attachments"):
        require_pdf_attachment_capability(provider_capabilities_for_kind("fake"))


def test_supported_attachment_capability_is_accepted() -> None:
    capabilities = ProviderCapabilities(provider="test", supports_pdf_attachments=True)
    require_pdf_attachment_capability(capabilities)
    assert capabilities.as_dict()["attachment_modes"] == ["none", "attachment"]

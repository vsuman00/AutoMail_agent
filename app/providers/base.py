"""Provider adapter contracts (ADR-008/011). Send + poll + reconcile; campaign
logic never sees SDKs."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.providers.dsn import DsnReport


@dataclass(frozen=True)
class ProviderCapabilities:
    """Provider features that policy may rely on before approval/send.

    PDF attachment delivery stays fail-closed until an adapter can carry the
    exact reviewed bytes through its transport. A provider must advertise this
    explicitly; the absence of a capability is not support.
    """

    provider: str
    supports_pdf_attachments: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "supports_pdf_attachments": self.supports_pdf_attachments,
            "attachment_modes": ["none", "attachment"]
            if self.supports_pdf_attachments
            else ["none"],
        }


def provider_capabilities_for_kind(provider_kind: str) -> ProviderCapabilities:
    """Return the explicit, versioned capability declaration for an adapter kind."""
    return {
        "fake": ProviderCapabilities(provider="fake", supports_pdf_attachments=True),
        "gmail": ProviderCapabilities(provider="gmail", supports_pdf_attachments=True),
    }.get(provider_kind, ProviderCapabilities(provider=provider_kind))


def require_pdf_attachment_capability(capabilities: ProviderCapabilities) -> None:
    if not capabilities.supports_pdf_attachments:
        raise ValueError(f"provider {capabilities.provider} does not support PDF attachments")


@dataclass(frozen=True)
class ProviderAttachment:
    filename: str
    content_type: str
    content: bytes
    sha256: str


@dataclass(frozen=True)
class ProviderMessage:
    to: str
    from_address: str
    from_name: str
    subject: str
    body: str
    rfc_message_id: str  # stable, platform-generated (ADR-007 reconciliation anchor)
    list_unsubscribe_mailto: str | None = None
    # follow-up threading (ADR-011): set only for follow-ups
    in_reply_to: str | None = None
    references: tuple[str, ...] = ()
    thread_id: str | None = None
    attachment: ProviderAttachment | None = None


@dataclass(frozen=True)
class ProviderResult:
    kind: str  # "accepted" | "rejected" | "retryable" | "timeout"
    provider_request_id: str | None = None
    thread_id: str | None = None  # Gmail threadId for follow-up threading
    error_class: str | None = None  # normalized: auth, permission, rate_limit, 5xx, …
    detail: str | None = None
    retry_after_seconds: float | None = None  # honored Retry-After


@dataclass(frozen=True)
class InboundMessage:
    """Normalized inbound message (provider-specifics already stripped)."""

    provider_message_id: str
    thread_id: str | None
    from_address: str
    subject: str
    in_reply_to: str | None
    references: tuple[str, ...]
    snippet: str  # short provider snippet only — never the full body
    is_dsn_hint: bool
    dsn: DsnReport | None  # parsed only when hinted
    received_at: datetime


@dataclass(frozen=True)
class InboundBatch:
    messages: tuple[InboundMessage, ...]
    new_cursor: str


class EmailProvider(Protocol):
    name: str
    capabilities: ProviderCapabilities

    async def submit(self, message: ProviderMessage, *, idempotency_key: str) -> ProviderResult: ...


class InboundProvider(Protocol):
    """ADR-011 polling contract (no public webhook endpoint anywhere)."""

    name: str

    async def current_cursor(self) -> str: ...
    async def fetch_inbound(self, cursor: str) -> InboundBatch: ...
    async def fetch_inbound_since(self, watermark: datetime) -> InboundBatch: ...
    async def find_sent(self, rfc_message_id: str) -> str | None: ...

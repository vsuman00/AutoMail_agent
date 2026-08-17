"""Provider adapter contracts (ADR-008/011). Send + poll + reconcile; campaign
logic never sees SDKs."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.providers.dsn import DsnReport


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

    async def submit(self, message: ProviderMessage, *, idempotency_key: str) -> ProviderResult: ...


class InboundProvider(Protocol):
    """ADR-011 polling contract (no public webhook endpoint anywhere)."""

    name: str

    async def current_cursor(self) -> str: ...
    async def fetch_inbound(self, cursor: str) -> InboundBatch: ...
    async def fetch_inbound_since(self, watermark: datetime) -> InboundBatch: ...
    async def find_sent(self, rfc_message_id: str) -> str | None: ...

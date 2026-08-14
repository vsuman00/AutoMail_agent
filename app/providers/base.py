"""Provider adapter contract (ADR-008). Campaign/send logic never sees SDKs."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderMessage:
    to: str
    from_address: str
    from_name: str
    subject: str
    body: str
    rfc_message_id: str  # stable, platform-generated (ADR-007 reconciliation anchor)
    list_unsubscribe_mailto: str | None = None


@dataclass(frozen=True)
class ProviderResult:
    kind: str  # "accepted" | "rejected" | "timeout"
    provider_request_id: str | None = None
    error_class: str | None = (
        None  # normalized: auth, permission, rate_limit, 5xx, invalid_recipient…
    )
    detail: str | None = None


class EmailProvider(Protocol):
    name: str

    async def submit(self, message: ProviderMessage, *, idempotency_key: str) -> ProviderResult: ...

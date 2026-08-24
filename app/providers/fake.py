"""Fake provider for dev + tests (ADR-008/011; DECISIONS D23).

- Send behavior scripted by recipient domain:
  {"timeout.test": "timeout", "reject.test": "reject", "authfail.test": "auth"}
- Scripted inbox: `inbox` list drives fetch_inbound; cursor is an integer index.
- `sent_registry` maps rfc_message_id → provider id for reconciliation tests.
"""

from datetime import UTC, datetime

from app.providers.base import (
    InboundBatch,
    InboundMessage,
    ProviderMessage,
    ProviderResult,
    provider_capabilities_for_kind,
)
from app.providers.dsn import DsnReport
from app.providers.errors import CursorExpiredError


class FakeProvider:
    name = "fake"
    capabilities = provider_capabilities_for_kind(name)

    def __init__(self, script: dict[str, str] | None = None) -> None:
        self.script = script or {}
        self.calls: list[ProviderMessage] = []
        self.inbox: list[InboundMessage] = []
        self.sent_registry: dict[str, str] = {}
        self._counter = 0

    async def submit(self, message: ProviderMessage, *, idempotency_key: str) -> ProviderResult:
        self.calls.append(message)
        domain = message.to.rsplit("@", 1)[-1]
        behavior = self.script.get(domain, self.script.get(message.to, "accept"))
        self._counter += 1
        if behavior == "timeout":
            return ProviderResult(kind="timeout", error_class="network_timeout")
        if behavior == "reject":
            return ProviderResult(
                kind="rejected", error_class="invalid_recipient", detail="scripted rejection"
            )
        if behavior == "auth":
            return ProviderResult(kind="rejected", error_class="auth", detail="invalid credentials")
        provider_id = f"fake-{self._counter}"
        self.sent_registry[message.rfc_message_id] = provider_id
        return ProviderResult(
            kind="accepted", provider_request_id=provider_id, thread_id=f"thread-{self._counter}"
        )

    async def current_cursor(self) -> str:
        return str(len(self.inbox))

    async def fetch_inbound(self, cursor: str) -> InboundBatch:
        if cursor == "expired":
            raise CursorExpiredError(cursor)
        start = int(cursor)
        return InboundBatch(messages=tuple(self.inbox[start:]), new_cursor=str(len(self.inbox)))

    async def fetch_inbound_since(self, watermark: datetime) -> InboundBatch:
        fresh = [m for m in self.inbox if m.received_at >= watermark]
        return InboundBatch(messages=tuple(fresh), new_cursor=str(len(self.inbox)))

    async def find_sent(self, rfc_message_id: str) -> str | None:
        return self.sent_registry.get(rfc_message_id)


def make_inbound(
    *,
    message_id: str,
    from_address: str,
    subject: str = "",
    in_reply_to: str | None = None,
    references: tuple[str, ...] = (),
    snippet: str = "",
    dsn: DsnReport | None = None,
    thread_id: str | None = None,
    received_at: datetime | None = None,
) -> InboundMessage:
    return InboundMessage(
        provider_message_id=message_id,
        thread_id=thread_id,
        from_address=from_address,
        subject=subject,
        in_reply_to=in_reply_to,
        references=references,
        snippet=snippet,
        is_dsn_hint=dsn is not None,
        dsn=dsn,
        received_at=received_at or datetime.now(UTC),
    )

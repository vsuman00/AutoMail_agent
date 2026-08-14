"""Fake provider for dev + tests (ADR-008; DECISIONS D23).

Scripted by recipient domain: {"timeout.test": "timeout", "reject.test": "reject"}.
Records every call so tests can prove exactly-once submission.
"""

from app.providers.base import ProviderMessage, ProviderResult


class FakeProvider:
    name = "fake"

    def __init__(self, script: dict[str, str] | None = None) -> None:
        self.script = script or {}
        self.calls: list[ProviderMessage] = []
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
        return ProviderResult(kind="accepted", provider_request_id=f"fake-{self._counter}")

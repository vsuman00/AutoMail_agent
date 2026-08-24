"""Gmail adapter (ADR-008/011). Owns MIME building, error normalization, and
history-cursor polling. All Google SDK calls live behind `GmailTransport` so
tests inject a fake transport and never touch google-api-python-client.
"""

import asyncio
import base64
from datetime import UTC, datetime
from email import message_from_bytes
from email.message import Message
from typing import Any, Protocol

from app.providers.base import (
    InboundBatch,
    InboundMessage,
    ProviderMessage,
    ProviderResult,
    provider_capabilities_for_kind,
)
from app.providers.dsn import looks_like_dsn, parse_dsn
from app.providers.errors import CursorExpiredError, classify_status
from app.providers.mime import build_mime


class GmailTransport(Protocol):
    """Synchronous Google API surface (wrapped in asyncio.to_thread)."""

    def send_raw(self, raw: bytes, *, thread_id: str | None = None) -> dict[str, Any]: ...
    def get_profile_history_id(self) -> str: ...
    def list_history(self, start_history_id: str) -> dict[str, Any]: ...
    def list_messages_since(self, after_epoch: int) -> tuple[list[str], str]: ...
    def get_message(self, message_id: str, *, full: bool) -> dict[str, Any]: ...
    def search_sent(self, rfc_message_id: str) -> str | None: ...


def _header_map(payload: dict[str, Any]) -> dict[str, str]:
    headers = payload.get("headers", []) or []
    return {h.get("name", "").casefold(): h.get("value", "") for h in headers}


def _to_inbound(raw: dict[str, Any]) -> InboundMessage:
    payload = raw.get("payload", {})
    headers = _header_map(payload)
    from_addr = headers.get("from", "")
    subject = headers.get("subject", "")
    content_type = headers.get("content-type", payload.get("mimeType", ""))
    dsn_hint = looks_like_dsn(from_addr, subject, content_type)
    refs = tuple(headers.get("references", "").split())
    return InboundMessage(
        provider_message_id=raw.get("id", ""),
        thread_id=raw.get("threadId"),
        from_address=from_addr,
        subject=subject,
        in_reply_to=headers.get("in-reply-to"),
        references=refs,
        snippet=raw.get("snippet", "")[:500],
        is_dsn_hint=dsn_hint,
        dsn=None,  # filled by the caller after a full fetch when hinted
        received_at=datetime.fromtimestamp(int(raw.get("internalDate", "0")) / 1000, tz=UTC),
    )


class GmailProvider:
    name = "gmail"
    capabilities = provider_capabilities_for_kind(name)

    def __init__(self, transport: GmailTransport) -> None:
        self.transport = transport

    async def submit(self, message: ProviderMessage, *, idempotency_key: str) -> ProviderResult:
        raw = build_mime(message)
        try:
            resp = await asyncio.to_thread(
                self.transport.send_raw, raw, thread_id=message.thread_id
            )
        except Exception as exc:  # googleapiclient.errors.HttpError and network errors
            status = getattr(getattr(exc, "resp", None), "status", None)
            reason = getattr(exc, "reason", "") or str(exc)
            retry_after = None
            headers = getattr(getattr(exc, "resp", None), "headers", None) or {}
            if "Retry-After" in headers:
                try:
                    retry_after = float(headers["Retry-After"])
                except ValueError:
                    retry_after = None
            if status is None:  # socket-level failure
                return ProviderResult(kind="timeout", error_class="network", detail=str(exc)[:200])
            classified = classify_status(int(status), str(reason))
            return ProviderResult(
                kind=classified.kind,
                error_class=classified.error_class,
                detail=str(reason)[:200],
                retry_after_seconds=retry_after,
            )
        return ProviderResult(
            kind="accepted",
            provider_request_id=resp.get("id"),
            thread_id=resp.get("threadId"),
        )

    async def current_cursor(self) -> str:
        return await asyncio.to_thread(self.transport.get_profile_history_id)

    async def fetch_inbound(self, cursor: str) -> InboundBatch:
        history = await asyncio.to_thread(self.transport.list_history, cursor)
        # Gmail returns 404 for an expired historyId — transport raises this
        return await self._collect(
            history.get("messages", []), str(history.get("historyId", cursor))
        )

    async def fetch_inbound_since(self, watermark: datetime) -> InboundBatch:
        ids, cursor = await asyncio.to_thread(
            self.transport.list_messages_since, int(watermark.timestamp())
        )
        return await self._collect([{"id": mid} for mid in ids], cursor)

    async def _collect(self, stubs: list[dict[str, Any]], new_cursor: str) -> InboundBatch:
        messages: list[InboundMessage] = []
        for stub in stubs:
            mid = stub.get("id")
            if not mid:
                continue
            meta = await asyncio.to_thread(self.transport.get_message, mid, full=False)
            inbound = _to_inbound(meta)
            if inbound.is_dsn_hint:
                full = await asyncio.to_thread(self.transport.get_message, mid, full=True)
                mime = _gmail_full_to_email_message(full)
                report = parse_dsn(mime) if mime is not None else None
                inbound = InboundMessage(**{**inbound.__dict__, "dsn": report})
            messages.append(inbound)
        return InboundBatch(messages=tuple(messages), new_cursor=new_cursor)

    async def find_sent(self, rfc_message_id: str) -> str | None:
        return await asyncio.to_thread(self.transport.search_sent, rfc_message_id)


def _gmail_full_to_email_message(full: dict[str, Any]) -> Message | None:
    """Gmail full payload → stdlib Message. Gmail returns parts as JSON; the most
    faithful path is requesting format=raw, which transports expose as `raw`."""
    raw = full.get("raw")
    if raw:
        return message_from_bytes(base64.urlsafe_b64decode(raw))
    return None


__all__ = ["GmailProvider", "GmailTransport", "CursorExpiredError"]

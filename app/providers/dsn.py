"""DSN (bounce) parsing — RFC 3464 (ADR-011; ARCH §14).

Mailbox APIs have no bounce webhooks: bounces arrive as mailer-daemon mail in our
own inbox. We parse the machine-readable `message/delivery-status` part for the
per-recipient status, and the `text/rfc822-headers` / `message/rfc822` part for
the original Message-ID. Anything we can't confidently parse is returned with
`original_message_id=None` and quarantined by the caller — never guessed.
"""

import re
from dataclasses import dataclass
from email.message import Message

DSN_SENDER_HINTS = ("mailerdaemon", "postmaster")  # matched against compacted sender
DSN_SUBJECT_HINTS = (
    "delivery status notification",
    "undelivered",
    "mail delivery failed",
    "delivery failure",
    "returned mail",
    "failure notice",
)


@dataclass(frozen=True)
class DsnReport:
    status: str | None  # e.g. "5.1.1"
    action: str | None  # e.g. "failed"
    original_message_id: str | None  # Message-ID of our original outreach
    diagnostic: str | None
    recipient: str | None

    @property
    def is_hard(self) -> bool:
        return bool(self.status and self.status.startswith("5."))

    @property
    def is_soft(self) -> bool:
        return bool(self.status and self.status.startswith("4."))


def looks_like_dsn(from_address: str, subject: str, content_type: str) -> bool:
    # compact the sender so "Mailer Daemon", "mailer-daemon@", etc. all match
    compact_sender = re.sub(r"[^a-z0-9]", "", from_address.casefold())
    if any(hint in compact_sender for hint in DSN_SENDER_HINTS):
        return True
    if "multipart/report" in content_type.casefold():
        return True
    return any(hint in subject.casefold() for hint in DSN_SUBJECT_HINTS)


def _extract_original_message_id(part: Message) -> str | None:
    """The original Message-ID lives in the returned headers of the bounced copy."""
    for header in ("Original-Message-ID", "Message-ID"):
        value = part.get(header)
        if value:
            return value.strip()
    # message/rfc822 wraps the original as a Message payload
    payload = part.get_payload()
    if isinstance(payload, list) and payload and isinstance(payload[0], Message):
        inner = payload[0]
        for header in ("Message-ID", "Original-Message-ID"):
            value = inner.get(header)
            if value:
                return value.strip()
    if isinstance(payload, str):
        # text/rfc822-headers arrives as a raw string block
        for line in payload.splitlines():
            for header in ("Original-Message-ID:", "Message-ID:"):
                if line.lower().startswith(header.lower()):
                    return line.split(":", 1)[1].strip()
    return None


def parse_dsn(msg: Message) -> DsnReport | None:
    """Parse a fetched bounce message. None = not actually a DSN."""
    status = action = diagnostic = recipient = None
    original_id: str | None = None
    found_report = False

    for part in msg.walk():
        content_type = part.get_content_type()
        if content_type == "message/delivery-status":
            found_report = True
            # payload is a list of Message blocks; the recipient block carries status
            blocks = part.get_payload()
            if isinstance(blocks, list):
                for block in blocks:
                    if not isinstance(block, Message):
                        continue
                    if block.get("Status"):
                        status = block.get("Status", "").strip()
                    if block.get("Action"):
                        action = block.get("Action", "").strip()
                    if block.get("Diagnostic-Code"):
                        diagnostic = block.get("Diagnostic-Code", "").strip()
                    if block.get("Final-Recipient"):
                        recipient = block.get("Final-Recipient", "").split(";")[-1].strip()
        elif content_type in ("text/rfc822-headers", "message/rfc822"):
            original_id = original_id or _extract_original_message_id(part)

    if not found_report and original_id is None:
        return None
    return DsnReport(
        status=status,
        action=action,
        original_message_id=original_id,
        diagnostic=diagnostic,
        recipient=recipient,
    )

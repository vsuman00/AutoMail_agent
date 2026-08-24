"""RFC 822 MIME construction (ADR-011).

Builds the exact bytes submitted to Gmail: our stable Message-ID (the ADR-007
reconciliation anchor), List-Unsubscribe header (ADR-015/D20), accurate From.
"""

import hashlib
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate

from app.providers.base import ProviderMessage


def build_mime(message: ProviderMessage, *, date_ts: float | None = None) -> bytes:
    mime = EmailMessage()
    mime["From"] = Address(display_name=message.from_name, addr_spec=message.from_address)
    mime["To"] = Address(addr_spec=message.to)
    mime["Subject"] = message.subject
    mime["Message-ID"] = message.rfc_message_id
    if date_ts is not None:
        mime["Date"] = formatdate(date_ts, localtime=False)
    if message.in_reply_to:
        mime["In-Reply-To"] = message.in_reply_to
    if message.references:
        mime["References"] = " ".join(message.references)
    if message.list_unsubscribe_mailto:
        # RFC 2369 — mailto form (one-click HTTPS deferred, DECISIONS D20)
        mime["List-Unsubscribe"] = f"<mailto:{message.list_unsubscribe_mailto}?subject=unsubscribe>"
    mime.set_content(message.body, subtype="plain", charset="utf-8")
    if message.attachment is not None:
        attachment = message.attachment
        if hashlib.sha256(attachment.content).hexdigest() != attachment.sha256:
            raise ValueError("attachment_hash_mismatch")
        maintype, subtype = attachment.content_type.split("/", 1)
        mime.add_attachment(
            attachment.content,
            maintype=maintype,
            subtype=subtype,
            filename=attachment.filename,
        )
    return mime.as_bytes()

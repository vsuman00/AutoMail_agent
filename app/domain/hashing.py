"""Draft content hashing (ADR-004) — the approval binds exactly this value."""

import hashlib


def content_hash(
    *,
    subject: str,
    body: str,
    attachment_ids: list[str],
    sender: str,
    recipient: str,
) -> str:
    parts = ["v1", subject, body, ",".join(sorted(attachment_ids)), sender, recipient]
    # length-prefixing makes concatenation unambiguous
    payload = "".join(f"{len(p)}:{p}|" for p in parts)
    return hashlib.sha256(payload.encode()).hexdigest()

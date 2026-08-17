"""Reply matching — normative algorithm ARCH §15.

Precedence: header (high) → provider thread (high) → subject+domain heuristic
(low). Only the heuristic lives here; header/thread matching needs live outreach
rows and stays in the inbound service. Low confidence never auto-acts.
"""

import re

_PREFIX_RE = re.compile(r"^\s*(re|fwd|fw|aw)\s*:\s*", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


def normalize_subject(subject: str) -> str:
    """Strip reply/forward prefixes (repeated), casefold, collapse whitespace."""
    subject = subject or ""
    previous = None
    while previous != subject:
        previous = subject
        subject = _PREFIX_RE.sub("", subject)
    return _WS_RE.sub(" ", subject).strip().casefold()


def sender_domain(from_address: str) -> str:
    """Extract the domain from a From value that may carry a display name."""
    match = re.search(r"[\w.+-]+@([\w.-]+)", from_address)
    return match.group(1).casefold() if match else ""


def sender_address(from_address: str) -> str:
    match = re.search(r"[\w.+-]+@[\w.-]+", from_address)
    return match.group(0).casefold() if match else ""

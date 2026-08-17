"""Deterministic reply classification — Tier A (ARCH §12 step 9; plan Phase 3 §1.3).

Always runs first and is the complete path when AUTOMAIL_LLM=off. Tier B (the LLM
classifier, Phase 4) may refine these classes but can never override the safety
rules: uncertain ⇒ pause (D19), OOO ⇒ pause (D18), unsubscribe ⇒ suppression (D20).

Classes (schema mirrors the Phase-4 agent contract):
unsubscribe · ooo · bounce · reply (positive/negative/interview distinctions are
left to the human — automation only needs "stop and hand over").
"""

import re
from dataclasses import dataclass

OOO_RE = re.compile(
    r"\b(out of (the )?office|automatic(ally)? reply|auto[- ]?respon(d|se)|"
    r"away (until|message)|annual leave|vacation (reply|message))\b",
    re.IGNORECASE,
)

UNSUBSCRIBE_RE = re.compile(
    r"\b(unsubscribe|stop ( emailing|these emails|contacting)|remove me|"
    r"opt[\s-]?out|do not contact|take me off)\b",
    re.IGNORECASE,
)

BOUNCE_SENDER_RE = re.compile(r"\bmailer[- ]?daemon\b|\bpostmaster\b", re.IGNORECASE)


@dataclass(frozen=True)
class ReplyClassification:
    kind: str  # "reply" | "unsubscribe" | "ooo" | "bounce"
    confidence: float
    rationale: str
    deterministic: bool = True


def classify(text: str, *, from_address: str) -> ReplyClassification:
    """Classify one inbound message deterministically. `text` is snippet + subject
    (the only inbound content the platform keeps — bodies by reference, ARCH §21)."""
    if UNSUBSCRIBE_RE.search(text):
        return ReplyClassification("unsubscribe", 1.0, "unsubscribe keyword matched")
    if OOO_RE.search(text):
        return ReplyClassification("ooo", 1.0, "out-of-office markers matched")
    if BOUNCE_SENDER_RE.search(from_address):
        # A mailer-daemon notice without a parsed DSN payload: never guess — the
        # caller quarantines it for review (ARCH §9.3 spoofed-DSN row).
        return ReplyClassification("bounce", 1.0, "mailer-daemon sender without DSN payload")
    return ReplyClassification("reply", 1.0, "no special markers — human reply")

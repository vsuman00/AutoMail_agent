"""Normalized provider error map (ARCH §14).

Pure function over (status, reason) so it's testable without Google's classes.
The Gmail adapter translates HttpError → (status, reason) and calls this.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassifiedError:
    error_class: (
        str  # auth | permission | rate_limit | temporary | permanent | invalid_recipient | unknown
    )
    kind: str  # provider result kind: rejected | retryable | timeout
    retryable: bool


def classify_status(status: int | None, reason: str = "") -> ClassifiedError:
    reason_lower = reason.casefold()
    if status in (401, 403) and "insufficient" in reason_lower:
        return ClassifiedError("permission", "rejected", retryable=False)
    if status == 401:
        return ClassifiedError("auth", "rejected", retryable=False)
    if status == 403:
        # Gmail uses 403 for both quota and permission errors
        if any(k in reason_lower for k in ("rate", "quota", "limit")):
            return ClassifiedError("rate_limit", "retryable", retryable=True)
        return ClassifiedError("permission", "rejected", retryable=False)
    if status == 429:
        return ClassifiedError("rate_limit", "retryable", retryable=True)
    if status is not None and 500 <= status < 600:
        return ClassifiedError("temporary_5xx", "retryable", retryable=True)
    if status == 400 and any(k in reason_lower for k in ("invalid", "recipient", "address")):
        return ClassifiedError("invalid_recipient", "rejected", retryable=False)
    if status is not None and 400 <= status < 500:
        return ClassifiedError("permanent_4xx", "rejected", retryable=False)
    return ClassifiedError("unknown", "timeout", retryable=False)


class CursorExpiredError(RuntimeError):
    """Gmail historyId is no longer valid — caller must watermark-resync."""

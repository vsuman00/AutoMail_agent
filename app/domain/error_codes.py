"""Stable operation/error codes (IMPLEMENTATION_PLAN Phase 3; ARCH §24).

Codes are part of the API contract: clients, dashboards and alerts match on
these strings. Never persist raw exception text in ``error_code`` columns —
exception details belong in redacted operator diagnostics, not user-facing
state (PII/secret-leak safety, THREAT_MODEL).
"""

from __future__ import annotations

# Operation lifecycle codes.
OPERATION_NOT_FOUND = "operation.not_found"
OPERATION_CONFLICT = "operation.conflict"
OPERATION_CANCELLED = "operation.cancelled"

# Generic command/validation codes.
VALIDATION_FAILED = "validation.failed"
NOT_AUTHORIZED = "authz.not_authorized"
WORKSPACE_CONTEXT_MISSING = "workspace.context_missing"
OPTIMISTIC_CONCURRENCY = "concurrency.stale_write"

# Runtime/provider codes.
PROVIDER_UNAVAILABLE = "provider.unavailable"
PROVIDER_OUTCOME_UNKNOWN = "provider.outcome_unknown"
RATE_LIMITED = "provider.rate_limited"
SEND_DISABLED = "send.disabled"

# Job-runner codes.
JOB_LEASE_LOST = "job.lease_lost"
JOB_PERMANENT_ERROR = "job.permanent_error"
JOB_EXHAUSTED = "job.exhausted"

ALL_CODES: frozenset[str] = frozenset(
    {
        OPERATION_NOT_FOUND,
        OPERATION_CONFLICT,
        OPERATION_CANCELLED,
        VALIDATION_FAILED,
        NOT_AUTHORIZED,
        WORKSPACE_CONTEXT_MISSING,
        OPTIMISTIC_CONCURRENCY,
        PROVIDER_UNAVAILABLE,
        PROVIDER_OUTCOME_UNKNOWN,
        RATE_LIMITED,
        SEND_DISABLED,
        JOB_LEASE_LOST,
        JOB_PERMANENT_ERROR,
        JOB_EXHAUSTED,
    }
)


def is_stable_code(code: str) -> bool:
    """True when `code` is a known stable code or namespaced `<domain>.<name>`."""
    if code in ALL_CODES:
        return True
    parts = code.split(".")
    return len(parts) == 2 and all(parts)

"""Eligibility engine v1 (ARCH §12 step 3; acceptance criterion: recorded decisions).

Pure function over an input snapshot — the DB writes happen in the campaign
service. Every evaluation returns reasons; "deny" if any hard rule fails.
"""

import hashlib
from dataclasses import dataclass, field

RULESET_VERSION = "eligibility/" + hashlib.sha256(b"v1|2026-08-14").hexdigest()[:12]

# Hard failure reason codes (any one => deny). "mx_unknown" is a warning only.
REASON_MISSING_PROVENANCE = "missing_provenance"
REASON_INVALID_EMAIL = "invalid_email_syntax"
REASON_DISPOSABLE = "disposable_domain"
REASON_MX_NONE = "domain_has_no_mx"
REASON_SUPPRESSED = "suppressed"
REASON_REGION_NOT_ALLOWED = "jurisdiction_not_allowed"
REASON_BASIS_MISSING = "outreach_basis_missing"
WARNING_MX_UNKNOWN = "mx_unverified"


@dataclass(frozen=True)
class EligibilityInput:
    email_syntax_ok: bool
    mx_status: str  # "ok" | "none" | "unknown"
    is_disposable: bool
    has_provenance: bool
    is_suppressed: bool
    jurisdiction_allowed: bool
    basis_ok: bool


@dataclass(frozen=True)
class EligibilityResult:
    decision: str  # "allow" | "deny"
    ruleset_version: str = RULESET_VERSION
    reasons: tuple[str, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)


def evaluate(inp: EligibilityInput) -> EligibilityResult:
    reasons: list[str] = []
    warnings: list[str] = []
    if not inp.has_provenance:
        reasons.append(REASON_MISSING_PROVENANCE)
    if not inp.email_syntax_ok:
        reasons.append(REASON_INVALID_EMAIL)
    if inp.is_disposable:
        reasons.append(REASON_DISPOSABLE)
    if inp.mx_status == "none":
        reasons.append(REASON_MX_NONE)
    elif inp.mx_status == "unknown":
        warnings.append(WARNING_MX_UNKNOWN)
    if inp.is_suppressed:
        reasons.append(REASON_SUPPRESSED)
    if not inp.jurisdiction_allowed:
        reasons.append(REASON_REGION_NOT_ALLOWED)
    if not inp.basis_ok:
        reasons.append(REASON_BASIS_MISSING)
    return EligibilityResult(
        decision="deny" if reasons else "allow",
        reasons=tuple(reasons),
        warnings=tuple(warnings),
    )

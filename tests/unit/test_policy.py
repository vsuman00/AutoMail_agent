from app.domain.policy import (
    REASON_DISPOSABLE,
    REASON_MX_NONE,
    REASON_REGION_NOT_ALLOWED,
    REASON_SUPPRESSED,
    WARNING_MX_UNKNOWN,
    EligibilityInput,
    evaluate,
)

GOOD = EligibilityInput(
    email_syntax_ok=True,
    mx_status="ok",
    is_disposable=False,
    has_provenance=True,
    is_suppressed=False,
    jurisdiction_allowed=True,
    basis_ok=True,
)


def test_all_good_allows() -> None:
    result = evaluate(GOOD)
    assert result.decision == "allow"
    assert not result.reasons


def test_suppressed_denies() -> None:
    result = evaluate(GOOD.__class__(**{**GOOD.__dict__, "is_suppressed": True}))
    assert result.decision == "deny"
    assert REASON_SUPPRESSED in result.reasons


def test_disposable_denies() -> None:
    result = evaluate(GOOD.__class__(**{**GOOD.__dict__, "is_disposable": True}))
    assert result.decision == "deny"
    assert REASON_DISPOSABLE in result.reasons


def test_mx_none_denies_but_unknown_only_warns() -> None:
    denied = evaluate(GOOD.__class__(**{**GOOD.__dict__, "mx_status": "none"}))
    assert denied.decision == "deny" and REASON_MX_NONE in denied.reasons
    warned = evaluate(GOOD.__class__(**{**GOOD.__dict__, "mx_status": "unknown"}))
    assert warned.decision == "allow" and WARNING_MX_UNKNOWN in warned.warnings


def test_region_default_deny() -> None:
    result = evaluate(GOOD.__class__(**{**GOOD.__dict__, "jurisdiction_allowed": False}))
    assert result.decision == "deny"
    assert REASON_REGION_NOT_ALLOWED in result.reasons


def test_ruleset_version_recorded() -> None:
    assert evaluate(GOOD).ruleset_version.startswith("eligibility/")

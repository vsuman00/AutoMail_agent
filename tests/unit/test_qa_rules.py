"""QA pipeline deterministic rules — plan Phase 4 §2.5 (the hard gates).

These run with no LLM and no DB: they are the "catch the fakes" layer (ARCH §9.3).
Hard-gated claims must appear verbatim (title-inflation defense), links must be on
the allowlist (fake-link defense), and the footer/opt-out must survive rewriting.
"""

from types import SimpleNamespace

from app.agents.qa import check_draft_rules
from app.db.models import CandidateClaim, Contact


def _contact(name: str = "Jane Doe") -> Contact:
    return SimpleNamespace(display_name=name, email_enc="", normalized_email_hash="h")  # type: ignore[return-value]


def _claim(
    text: str, *, claim_type: str = "title", hard_gated: bool = True, cid: str = "c1"
) -> CandidateClaim:
    c = CandidateClaim(
        claim_text=text,
        claim_type=claim_type,
        hard_gated=hard_gated,
        source="s",
        verified_by_user=True,
    )
    object.__setattr__(c, "id", cid)
    return c


BASE = {
    "contact": _contact(),
    "company_name": "Acme Corp",
    "sender_address": "1 Main St, City",
    "links_allowlist": [],
}


def _ok_body(claim_text: str = "AI Engineer Intern (title exactly as held)") -> str:
    return (
        "Hi Jane,\n\n"
        f"I'm applying because {claim_text}\n\n"
        "--\nOwner\n1 Main St, City\n"
        "If you'd rather not hear from me, just reply 'unsubscribe' and I won't "
        "contact you again.\n"
    )


def test_clean_draft_passes() -> None:
    claim = _claim("AI Engineer Intern (title exactly as held)")
    check = check_draft_rules(
        subject="Exploring roles at Acme",
        body=_ok_body(),
        claims=[claim],
        claims_used_ids=["c1"],
        **BASE,
    )
    assert check.ok, check.status


def test_title_inflation_rejected() -> None:
    """'AI Engineer Intern' must not become 'AI Engineer' (Gate 4 criterion)."""
    claim = _claim("AI Engineer Intern (title exactly as held)")
    inflated = _ok_body("I'm an AI Engineer and love building things")
    check = check_draft_rules(
        subject="hi",
        body=inflated,
        claims=[claim],
        claims_used_ids=["c1"],
        **BASE,
    )
    assert not check.ok
    assert check.status.startswith("rejected:title_inflation")


def test_hard_gated_not_verbatim_rejected() -> None:
    claim = _claim("Machine Learning Engineer at Northwind Labs, 2024–2025", claim_type="employer")
    body = _ok_body("I worked at a startup doing ML")
    check = check_draft_rules(
        subject="hi",
        body=body,
        claims=[claim],
        claims_used_ids=["c1"],
        **BASE,
    )
    assert not check.ok
    assert check.status.startswith("rejected:hard_gated_not_verbatim")


def test_fake_link_rejected() -> None:
    claim = _claim("AI Engineer Intern", hard_gated=False, claim_type="skill")
    body = _ok_body("See my portfolio at https://fake-portfolio.example.com today")
    check = check_draft_rules(
        subject="hi",
        body=body,
        claims=[claim],
        claims_used_ids=["c1"],
        links_allowlist=["https://real.example.com"],
        contact=BASE["contact"],
        company_name=BASE["company_name"],
        sender_address=BASE["sender_address"],
    )
    assert not check.ok
    assert check.status.startswith("rejected:url_not_allowlisted")


def test_allowlisted_link_passes() -> None:
    claim = _claim("AI Engineer Intern", hard_gated=False, claim_type="skill")
    body = _ok_body("My work: https://real.example.com/portfolio.")
    check = check_draft_rules(
        subject="hi",
        body=body,
        claims=[claim],
        claims_used_ids=["c1"],
        links_allowlist=["https://real.example.com/portfolio"],
        contact=BASE["contact"],
        company_name=BASE["company_name"],
        sender_address=BASE["sender_address"],
    )
    assert check.ok, check.status


def test_missing_opt_out_rejected() -> None:
    claim = _claim("AI Engineer Intern")
    body = "Hi Jane,\nI'm an AI Engineer Intern.\n--\nOwner\n1 Main St, City\n"
    check = check_draft_rules(
        subject="hi", body=body, claims=[claim], claims_used_ids=["c1"], **BASE
    )
    assert not check.ok
    assert "opt_out" in check.status


def test_deceptive_subject_rejected() -> None:
    claim = _claim("AI Engineer Intern")
    check = check_draft_rules(
        subject="Re: Quick question about the role",
        body=_ok_body(),
        claims=[claim],
        claims_used_ids=["c1"],
        **BASE,
    )
    assert not check.ok
    assert "deceptive" in check.status


def test_unknown_claim_ref_rejected() -> None:
    claim = _claim("AI Engineer Intern")
    check = check_draft_rules(
        subject="hi",
        body=_ok_body(),
        claims=[claim],
        claims_used_ids=["does-not-exist"],
        **BASE,
    )
    assert not check.ok
    assert check.status.startswith("rejected:unknown_claim_ref")


def test_wrong_recipient_greeting_rejected() -> None:
    claim = _claim("AI Engineer Intern")
    body = _ok_body().replace("Hi Jane,", "Hi Robert,")
    check = check_draft_rules(
        subject="hi", body=body, claims=[claim], claims_used_ids=["c1"], **BASE
    )
    assert not check.ok
    assert "recipient_name_mismatch" in check.status

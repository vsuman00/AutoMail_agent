import pytest

from app.domain.emails import EmailNormalizationError, normalize_email, syntax_ok


def test_casefold_and_trim() -> None:
    n = normalize_email("  John.Doe@Example.COM ")
    assert n.address == "john.doe@example.com"
    assert n.domain == "example.com"


def test_plus_tag_stripped_for_plus_domains_in_hash_only() -> None:
    n = normalize_email("john.doe+jobs@gmail.com")
    assert n.address == "john.doe+jobs@gmail.com"  # display keeps the tag
    assert n.hash_input == "john.doe@gmail.com"  # dedup hash drops it


def test_plus_tag_kept_for_other_domains() -> None:
    n = normalize_email("jane+hr@acme-corp.com")
    assert n.hash_input == "jane+hr@acme-corp.com"


def test_googlemail_alias() -> None:
    assert normalize_email("a@googlemail.com").hash_input == "a@gmail.com"


def test_idna_domain() -> None:
    n = normalize_email("user@münchen.de")
    assert n.domain == "xn--mnchen-3ya.de"
    assert n.hash_input == "user@xn--mnchen-3ya.de"


@pytest.mark.parametrize("raw", ["not-an-email", "a@@b.com", "@b.com", "a@", "a@b@c.com"])
def test_normalize_rejects(raw: str) -> None:
    with pytest.raises(EmailNormalizationError):
        normalize_email(raw)


@pytest.mark.parametrize("raw", ["a b@c.com", "a..b@c.com", "a@c"])
def test_syntax_rejects(raw: str) -> None:
    assert not syntax_ok(normalize_email(raw))


def test_normalize_rejects_bad_domain() -> None:
    with pytest.raises(EmailNormalizationError):
        normalize_email("a@.com")


def test_syntax_accepts_normal() -> None:
    assert syntax_ok(normalize_email("recruiter@acme-corp.co.uk"))

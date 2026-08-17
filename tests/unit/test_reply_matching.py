"""§15 matching primitives: subject normalization + sender extraction."""

from app.domain.reply_matching import normalize_subject, sender_address, sender_domain


def test_normalize_subject_strips_repeated_prefixes() -> None:
    assert normalize_subject("Re: Re: FW: Hello   World") == "hello world"
    assert normalize_subject("  re:exploring roles ") == "exploring roles"


def test_normalize_subject_casefold_and_whitespace() -> None:
    assert normalize_subject("Exploring  AI\tRoles") == "exploring ai roles"


def test_normalize_subject_prefix_inside_not_stripped() -> None:
    assert normalize_subject("About re: branding") == "about re: branding"


def test_sender_domain_handles_display_name() -> None:
    assert sender_domain("Jane Doe <jane@ACME.com>") == "acme.com"
    assert sender_domain("jane@acme.com") == "acme.com"
    assert sender_domain("no-address-here") == ""


def test_sender_address_casefolded() -> None:
    assert sender_address("Jane <Jane@Acme.COM>") == "jane@acme.com"
    assert sender_address("???") == ""

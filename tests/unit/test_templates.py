import pytest

from app.domain.templates import OPT_OUT_LINE, lint_template, render_template

VALID_BODY = "Hi {{recipient_first_name}},\n\n{{sender_address}}\n{{opt_out_line}}"


def test_lint_passes_valid() -> None:
    assert lint_template("Hello {{recipient_first_name}}", VALID_BODY).ok


def test_lint_requires_footer_placeholders() -> None:
    result = lint_template("Hi", "just a body")
    assert not result.ok
    assert any("missing_footer_placeholders" in e for e in result.errors)


def test_lint_rejects_unknown_variables() -> None:
    result = lint_template("{{secret_plan}}", VALID_BODY)
    assert not result.ok
    assert any("unknown_variables" in e for e in result.errors)


def test_lint_rejects_deceptive_subject() -> None:
    assert not lint_template("Re: your application", VALID_BODY).ok
    assert not lint_template("Fwd: offer", VALID_BODY).ok


def test_lint_rejects_urgency() -> None:
    assert not lint_template("URGENT: act now", VALID_BODY).ok


def test_render_fills_values() -> None:
    out = render_template(
        "Hi {{recipient_first_name}}, {{opt_out_line}}",
        {"recipient_first_name": "Jane", "opt_out_line": OPT_OUT_LINE},
    )
    assert out == f"Hi Jane, {OPT_OUT_LINE}"


def test_render_missing_value_raises() -> None:
    with pytest.raises(KeyError):
        render_template("{{company_name}}", {})

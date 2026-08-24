"""Stable error-code contract (Phase 3: durable operation/error codes)."""

from app.domain.error_codes import ALL_CODES, VALIDATION_FAILED, is_stable_code


def test_all_codes_are_namespaced() -> None:
    for code in ALL_CODES:
        assert code.count(".") == 1, f"code must be <domain>.<name>: {code}"
        assert is_stable_code(code)


def test_unknown_freeform_text_is_rejected() -> None:
    assert not is_stable_code("some raw exception text")
    assert not is_stable_code("")
    assert not is_stable_code("a.b.c")  # too deep — not a stable shape
    assert is_stable_code("custom_domain.custom_name")  # valid namespaced shape


def test_known_codes_resolve() -> None:
    assert is_stable_code(VALIDATION_FAILED)

from app.domain.disposable import is_disposable


def test_known_disposable() -> None:
    assert is_disposable("mailinator.com")
    assert is_disposable("Mailinator.COM")  # case-insensitive


def test_real_domain_not_disposable() -> None:
    assert not is_disposable("acme-corp.com")

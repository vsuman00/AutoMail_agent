import pytest

from app.core.crypto import (
    CryptoError,
    decrypt_str,
    email_hash,
    encrypt_str,
    generate_master_key,
    get_fernet,
    hmac_pepper,
)


@pytest.fixture
def master_key() -> str:
    return generate_master_key()


def _no_keyring() -> bytes | None:
    return None


def test_encrypt_roundtrip(master_key: str) -> None:
    f = get_fernet(env="dev", environ={"AUTOMAIL_MASTER_KEY": master_key}, keyring_get=_no_keyring)
    token = encrypt_str(f, "recruiter@example.com")
    assert "recruiter" not in token
    assert decrypt_str(f, token) == "recruiter@example.com"


def test_email_hash_is_stable_and_distinct(master_key: str) -> None:
    pepper = hmac_pepper(master_key.encode())
    h1 = email_hash(pepper, "a@b.co")
    assert h1 == email_hash(pepper, "a@b.co")
    assert h1 != email_hash(pepper, "c@d.co")
    assert len(h1) == 64


def test_missing_key_raises_with_guidance() -> None:
    with pytest.raises(CryptoError, match="master key unavailable"):
        get_fernet(env="dev", environ={}, keyring_get=_no_keyring)


def test_prod_forbids_env_key(master_key: str) -> None:
    with pytest.raises(CryptoError, match="forbidden in prod"):
        get_fernet(env="prod", environ={"AUTOMAIL_MASTER_KEY": master_key}, keyring_get=_no_keyring)


def test_invalid_key_format() -> None:
    with pytest.raises(CryptoError, match="invalid master key"):
        get_fernet(env="dev", environ={"AUTOMAIL_MASTER_KEY": "not-a-key"}, keyring_get=_no_keyring)

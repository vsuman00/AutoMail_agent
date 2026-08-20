"""Field encryption (Fernet) + keyed hashes for dedup (ARCH §22, ADR-017).

Master key lives in the macOS Keychain (written by scripts/bootstrap.sh).
An env-var fallback exists for non-prod only (CI, containers). The HMAC used for
dedup hashes derives from the master key via a separate one-way pepper — the
encryption key is never reused as the hash key.
"""

import hashlib
import hmac
import os
from collections.abc import Callable, Mapping

from cryptography.fernet import Fernet

KEYRING_SERVICE = "automail"
KEYRING_ITEM = "master-key"
MASTER_KEY_ENV = "AUTOMAIL_MASTER_KEY"


class CryptoError(RuntimeError):
    pass


def _key_from_keyring() -> bytes | None:
    try:
        import keyring

        value = keyring.get_password(KEYRING_SERVICE, KEYRING_ITEM)
    except Exception:
        return None
    return value.encode() if value else None


def _key_from_env(environ: Mapping[str, str]) -> bytes | None:
    value = environ.get(MASTER_KEY_ENV)
    return value.encode() if value else None


def resolve_master_key(
    *,
    env: str,
    environ: Mapping[str, str] = os.environ,
    keyring_get: Callable[[], bytes | None] | None = None,
) -> bytes:
    get = keyring_get or _key_from_keyring
    key = get()
    source = "keyring"
    if key is None:
        key = _key_from_env(environ)
        source = "env"
    if key is None:
        raise CryptoError(
            "master key unavailable — run scripts/bootstrap.sh (keychain) "
            "or set AUTOMAIL_MASTER_KEY (non-prod only)"
        )
    if env == "prod" and source == "env":
        raise CryptoError("env master key is forbidden in prod; use the OS keychain")
    return key


def _resolve_fernet_key(
    *,
    env: str,
    environ: Mapping[str, str],
    keyring_get: Callable[[], bytes | None] | None,
) -> bytes:
    """Single source of truth for key resolution used by every crypto helper, so
    the `_key_from_keyring` seam (pinned to None in tests) is always honored even
    when the OS keychain holds a real key."""
    return resolve_master_key(env=env, environ=environ, keyring_get=keyring_get)


def get_fernet(
    *,
    env: str,
    environ: Mapping[str, str] = os.environ,
    keyring_get: Callable[[], bytes | None] | None = None,
) -> Fernet:
    key = _resolve_fernet_key(env=env, environ=environ, keyring_get=keyring_get)
    try:
        return Fernet(key)
    except ValueError as exc:
        raise CryptoError("invalid master key format (expect urlsafe-base64 Fernet key)") from exc


def get_pepper(
    *,
    env: str,
    environ: Mapping[str, str] = os.environ,
    keyring_get: Callable[[], bytes | None] | None = None,
) -> bytes:
    """The dedup-hash key, derived from the same master key (domain-separated)."""
    return hmac_pepper(_resolve_fernet_key(env=env, environ=environ, keyring_get=keyring_get))


def generate_master_key() -> str:
    return Fernet.generate_key().decode()


def encrypt_str(fernet: Fernet, plaintext: str) -> str:
    return fernet.encrypt(plaintext.encode()).decode()


def decrypt_str(fernet: Fernet, token: str) -> str:
    return fernet.decrypt(token.encode()).decode()


def hmac_pepper(master_key: bytes) -> bytes:
    """Derive the dedup-hash key from the master key (domain-separated)."""
    return hashlib.sha256(b"automail/hmac-pepper/v1|" + master_key).digest()


def email_hash(pepper: bytes, normalized_email: str) -> str:
    return hmac.new(pepper, normalized_email.encode(), hashlib.sha256).hexdigest()

"""Email normalization and syntax validation (ARCH §17; DECISIONS D22).

Hash input policy: casefold, IDNA-encode the domain, map googlemail.com→gmail.com,
and strip plus-tags only for domains known to support plus-addressing. The
*display* address keeps the original form; the hash input is what dedup and
suppression use.
"""

import re
from dataclasses import dataclass

PLUS_TAG_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
}
DOMAIN_ALIASES = {"googlemail.com": "gmail.com"}

LOCAL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~@-]+$")
DOMAIN_RE = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$")


@dataclass(frozen=True)
class NormalizedEmail:
    address: str  # canonical display form: casefolded, IDNA domain
    hash_input: str  # canonical dedup/suppression form (plus-tag stripped where applicable)
    domain: str


class EmailNormalizationError(ValueError):
    pass


def normalize_email(raw: str) -> NormalizedEmail:
    value = raw.strip().casefold()
    if value.count("@") != 1:
        raise EmailNormalizationError("must contain exactly one @")
    local, domain = value.split("@")
    if not local or not domain:
        raise EmailNormalizationError("empty local part or domain")
    try:
        domain = domain.encode("idna").decode("ascii")
    except (UnicodeError, ValueError) as exc:
        raise EmailNormalizationError(f"invalid internationalized domain: {exc}") from exc
    domain = DOMAIN_ALIASES.get(domain, domain)
    hash_local = local
    if domain in PLUS_TAG_DOMAINS and "+" in local:
        hash_local = local.split("+", 1)[0]
    return NormalizedEmail(
        address=f"{local}@{domain}",
        hash_input=f"{hash_local}@{domain}",
        domain=domain,
    )


def syntax_ok(normalized: NormalizedEmail) -> bool:
    """Syntax only — never proof of existence (MX check covers the domain)."""
    address = normalized.address
    if len(address) > 254 or " " in address or ".." in address:
        return False
    local, _, domain = address.partition("@")
    if not (1 <= len(local) <= 64):
        return False
    if not LOCAL_RE.match(local):
        return False
    return bool(DOMAIN_RE.match(domain))

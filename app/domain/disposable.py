"""Vendored disposable-email blocklist (DECISIONS D22 — free, local, no vendor).

Intentionally small and reviewable; extend by editing this set (or replace with a
synced list later). These domains are for throwaway inboxes, not recruiters.
"""

DISPOSABLE_DOMAINS: frozenset[str] = frozenset(
    {
        "mailinator.com",
        "tempmail.com",
        "temp-mail.org",
        "10minutemail.com",
        "guerrillamail.com",
        "guerrillamail.net",
        "sharklasers.com",
        "yopmail.com",
        "trashmail.com",
        "trashmail.net",
        "getnada.com",
        "dispostable.com",
        "maildrop.cc",
        "fakeinbox.com",
        "mintemail.com",
        "throwawaymail.com",
        "moakt.com",
        "emailondeck.com",
        "spamgourmet.com",
        "mytemp.email",
        "tmpmail.org",
        "burnermail.io",
        "inboxkitten.com",
        "anonymbox.com",
        "courrieltemporaire.com",
    }
)


def is_disposable(domain: str) -> bool:
    return domain.casefold() in DISPOSABLE_DOMAINS

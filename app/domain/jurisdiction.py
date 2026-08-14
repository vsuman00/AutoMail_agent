"""Jurisdiction policy defaults (DECISIONS D21; DATA_MODEL `jurisdiction_policy`).

Single source of truth — imported by migration 0002 (bulk insert) and by test
fixtures. `region` is a policy key: an ISO country code, the pseudo-region "EU",
or the "*" default-deny catch-all. NOT legal advice; the owner confirms with
counsel before production sending (DECISIONS O1).
"""

# ISO codes mapped to the "EU" policy row (EU member states + EEA).
EU_COUNTRIES: frozenset[str] = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
        "IS",
        "LI",
        "NO",
    }
)

JURISDICTION_DEFAULTS: list[dict[str, object]] = [
    {
        "region": "*",
        "allowed": False,
        "required_basis": [],
        "footer_profile": "blocked",
        "send_window": {"start": "09:00", "end": "17:00", "business_days": True},
        "notes": "Default deny — owner must allowlist the region (O1). Not legal advice.",
    },
    {
        "region": "US",
        "allowed": True,
        "required_basis": ["b2b_legitimate_interest", "opt_in"],
        "footer_profile": "can_spam",
        "send_window": {"start": "08:00", "end": "18:00", "business_days": True},
        "notes": "CAN-SPAM footer mandatory; honor opt-outs promptly.",
    },
    {
        "region": "EU",
        "allowed": True,
        "required_basis": ["b2b_legitimate_interest"],
        "footer_profile": "gdpr",
        "send_window": {"start": "09:00", "end": "17:00", "business_days": True},
        "notes": "GDPR Art. 21: objection => immediate suppression + stop processing.",
    },
    {
        "region": "GB",
        "allowed": True,
        "required_basis": ["b2b_legitimate_interest"],
        "footer_profile": "gdpr",
        "send_window": {"start": "09:00", "end": "17:00", "business_days": True},
        "notes": "UK GDPR + PECR; corporate subscribers, legitimate interest.",
    },
    {
        "region": "CA",
        "allowed": False,
        "required_basis": [],
        "footer_profile": "blocked",
        "send_window": {"start": "09:00", "end": "17:00", "business_days": True},
        "notes": "CASL — blocked pending explicit owner review.",
    },
]


def resolve_policy_key(country_code: str | None) -> str:
    """Map a contact's ISO country to a jurisdiction_policy region key."""
    if not country_code:
        return "*"
    code = country_code.strip().upper()
    if code in EU_COUNTRIES:
        return "EU"
    if code in {"US", "GB", "CA"}:
        return code
    return "*"

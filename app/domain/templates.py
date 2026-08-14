"""Message template engine + compliance linter (ADR-015).

Templates use {{variable}} placeholders from a CLOSED set — free-form injection
points do not exist. The linter refuses activation without the compliance footer
placeholders and rejects deceptive subjects. The opt-out line is a fixed constant
so its wording can never be edited away.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

CLOSED_VARIABLES: frozenset[str] = frozenset(
    {
        "recipient_first_name",
        "recipient_name",
        "company_name",
        "role_title",
        "sender_name",
        "sender_headline",
        "claim_sentence",
        "sender_address",
        "opt_out_line",
    }
)
REQUIRED_FOOTER_VARIABLES: frozenset[str] = frozenset({"sender_address", "opt_out_line"})

VAR_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
DECEPTIVE_SUBJECT_RE = re.compile(r"^\s*(re|fw|fwd)\s*:", re.IGNORECASE)
URGENCY_RE = re.compile(
    r"\b(urgent|act now|limited time|final notice|last chance|expires today)\b", re.IGNORECASE
)

OPT_OUT_LINE = (
    "If you'd rather not hear from me, just reply 'unsubscribe' and I won't contact you again."
)


@dataclass(frozen=True)
class LintResult:
    ok: bool
    errors: tuple[str, ...] = field(default_factory=tuple)


def lint_template(subject_tpl: str, body_tpl: str) -> LintResult:
    errors: list[str] = []
    if not subject_tpl.strip():
        errors.append("subject_empty")
    if DECEPTIVE_SUBJECT_RE.search(subject_tpl):
        errors.append("subject_deceptive_prefix")
    if URGENCY_RE.search(subject_tpl):
        errors.append("subject_misleading_urgency")
    used = set(VAR_RE.findall(subject_tpl)) | set(VAR_RE.findall(body_tpl))
    unknown = used - CLOSED_VARIABLES
    if unknown:
        errors.append(f"unknown_variables:{','.join(sorted(unknown))}")
    body_vars = set(VAR_RE.findall(body_tpl))
    missing_footer = REQUIRED_FOOTER_VARIABLES - body_vars
    if missing_footer:
        errors.append(f"missing_footer_placeholders:{','.join(sorted(missing_footer))}")
    return LintResult(ok=not errors, errors=tuple(errors))


def render_template(tpl: str, values: Mapping[str, str]) -> str:
    """Render with the closed variable set; unknown/leftover placeholders raise."""

    def _sub(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"missing template value: {key}")
        return values[key]

    rendered = VAR_RE.sub(_sub, tpl)
    if VAR_RE.search(rendered):
        raise ValueError("template render produced nested placeholders")
    return rendered

# ADR-015: Template compliance linting

- **Status:** Accepted/implemented — baseline; not a legal-compliance claim
- **Defines:** deterministic template linting and `template_version` constraints

## Context

CAN-SPAM requires sender identification, a physical postal address, and a working
opt-out in every commercial message. The original design said "include required
information" but had no mechanism that makes a non-compliant template
*impossible to send*.

## Decision

A deterministic **template linter** runs at `template_version` creation:

- must contain `{{sender_address}}` and `{{opt_out_line}}` placeholders
  (footer assembled by the system, not typed by hand);
- may only use variables from the closed variable set (no free-form injection
  points);
- subject lint: no fake `Re:`/`Fwd:`, no misleading-urgency patterns;
- links must come from the candidate allowlist placeholders only.

`lint_status` must be `passed` for activation; campaigns cannot be approved on an
unlinted version; the send gate additionally blocks when
`sending_identity.physical_postal_address` is unset (DECISIONS O2). Every send
adds a `List-Unsubscribe: <mailto:>` header (DECISIONS D20).

## Consequences

- Compliance is enforced by the type/state system, not by reviewer memory.
- Footer content is assembled at send time from identity data — always current.

## Alternatives considered

Human checklist (rejected: the whole point is that humans forget).

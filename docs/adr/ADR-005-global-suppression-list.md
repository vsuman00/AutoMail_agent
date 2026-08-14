# ADR-005: Global, hash-only, deletion-surviving suppression list

- **Status:** Accepted (2026-08-14)
- **Implements:** ARCHITECTURE §16; DATA_MODEL `suppression_entry`; DECISIONS D20

## Context

CAN-SPAM requires honoring opt-outs; GDPR Art. 21 grants an absolute objection
right for direct marketing. The worst outcome is re-contacting someone who opted
out because their contact row was deleted and later re-imported.

## Decision

One global `suppression_entry` table keyed by **HMAC hash only** (no plaintext
needed), scoped `email` or `domain`, with reason/source/actor, active flag, and
default-forever expiry. Suppression is checked at eligibility *and* inside the
send-gate transaction. Deleting a contact never deletes the suppression hash.
Deactivation is operator-only and audited. Sources: reply keywords
(stop/unsubscribe/remove/opt out), `List-Unsubscribe` mailto replies, hard bounces,
manual entry, sheet `do_not_contact` flags.

## Consequences

- Acceptance criterion 3 (unsubscribe applies globally) is structural.
- Privacy-preserving: the list works even with zero plaintext addresses.
- Retention tension (erasure vs. suppression) is documented in DECISIONS O3.

## Alternatives considered

Per-campaign opt-outs (rejected: cross-campaign leakage); plaintext suppression
list (rejected: unnecessary PII at rest).

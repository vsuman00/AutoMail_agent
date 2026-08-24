# ADR-004: Immutable drafts with hash-bound, expiring approval

- **Status:** Accepted/implemented — initial-approval baseline; amended by ADR-021
- **Defines:** content-hash approval; target immutable revisions bind the full envelope

## Context

"Human approves every message" is only meaningful if what is sent is *bit-for-bit
what was approved*. Silent post-approval edits (a template change, a resumed
session, a bug) must invalidate the approval mechanically, not by convention.

## Decision

`message_draft` rows are immutable; edits create new rows. Each draft has
`content_hash = sha256(subject ‖ body ‖ attachment ids ‖ sender ‖ recipient)`.
An `approval` row binds that hash and carries `expires_at` (default 14 days).
The send-gate transaction recomputes the hash and checks expiry; mismatch or
expiry ⇒ no send, draft returns to `DRAFTING`. One approved draft per
(outreach, stage) via partial unique index.

**Current limitation:** the baseline updates operational QA fields on `message_draft`;
full immutable edit/revision semantics and expanded envelope/evidence/resume binding are
ADR-021/DATA_MODEL target work.

## Consequences

- Approval is verifiable cryptography-adjacent bookkeeping, not a UI flag.
- Stale drafts self-expire; regeneration is capped (3 attempts → review).
- The review UI must display exactly the hash-covered artifacts (incl. resume
  version) so the human sees what the hash sees.

## Alternatives considered

Version-pointer approval (rejected: pointer drift); no expiry (rejected: month-old
drafts are contextually stale).

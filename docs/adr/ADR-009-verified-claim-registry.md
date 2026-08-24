# ADR-009: Verified claim registry constrains all personalization

- **Status:** Accepted/implemented — baseline; target strengthened by ADR-021
- **Implements:** candidate-claim baseline; DATA_MODEL `candidate_claim`

## Context

The owner requires that the system never inflates their experience (e.g. "AI
Engineer Intern" must never become "AI Engineer"). Free-form LLM drafting over a
resume makes that failure likely, not just possible.

## Decision

Candidate facts live in a `candidate_claim` registry: typed (`title`, `employer`,
`date_range`, `degree`, `skill`, `project`, `achievement`), sourced, dated, and
**verified by the user** before use. The drafting agent receives only active,
verified claims (as system-injected data) and must cite claim ids per sentence;
`draft_claim_reference` rows persist the mapping. No citation ⇒ reject or rewrite.

## Consequences

- The registry and draft references provide a traceability baseline, but current
  free-text QA does not prove complete proposition coverage. ADR-021's strict compiler
  and sentence ledger are required before claiming every factual sentence is grounded.
- Claim edits are explicit user actions with audit — never agent actions.
- The claim registry is also the deterministic fallback's content source, so
  LLM-off mode is equally truthful.

## Alternatives considered

Resume-as-prompt (rejected: unverifiable spans); post-hoc fact-checking only
(rejected: generation-time constraint is stronger).

# ADR-016: Tiered claim gating + prompt regression harness

- **Status:** Accepted/implemented — historical baseline; ADR-021 governs target send eligibility
- **Defines:** current hard/soft claim QA and prompt-regression baseline

## Context

"Every sentence maps to a claim" cannot be fully verified deterministically —
sentence→fact alignment is partly a judgment call. But some categories are too
dangerous for judgment calls: an inflated job title is a lie to a recruiter even
if a model finds it plausible.

## Decision

Two enforcement tiers on `claim_type`:

- **Hard-gated** (`title`, `employer`, `date_range`, `degree`): a draft sentence
  asserting any of these without a `draft_claim_reference` to an active verified
  claim ⇒ **automatic reject**, no human override path except editing the draft.
  The system diff-checks for title inflation patterns (e.g. dropping "Intern").
- **Soft-gated** (`skill`, `project`, `achievement`): missing evidence ⇒ warning
  surfaced in the review UI; human decides.

Additionally, a **prompt regression harness**: golden YAML cases (known-good,
seeded hallucinations, injection-laced job descriptions, fake-link attempts)
execute in CI per `prompt_version` with a stubbed model, plus a scheduled live
eval on the free tier. Failing harness ⇒ prompt version cannot ship.

## Consequences

- Acceptance criteria 5 and 14 become measurable (unsupported-claim rate,
  hard-gate leak rate = target 0).
- Prompt edits are versioned releases with test evidence.

## Alternatives considered

LLM-only fact checking (rejected for hard categories: probabilistic guard for a
deterministic requirement).

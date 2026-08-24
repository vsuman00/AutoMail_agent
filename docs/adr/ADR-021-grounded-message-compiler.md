# ADR-021: Strict Grounded Message Compiler

- **Status:** Accepted target — not implemented
- **Builds on:** ADR-003, ADR-004, ADR-009, ADR-016, ADR-018
- **Defines target:** ARCHITECTURE §11 and AGENT_SAFETY.md

## Context

Prompt instructions, JSON schemas, claim-id lists and a second LLM cannot guarantee
that free text contains no unsupported factual clause. Current QA catches important
cases but not complete proposition coverage or company/role scope.

## Decision

1. Production sending uses **strict mode**.
2. One immutable recipient envelope binds contact, source row/version, recipient,
   company, recruiter title, target role, candidate profile, research set, resume,
   policy, template, voice and compiler versions.
3. Candidate, recipient, company, role and system facts are immutable, scoped evidence
   atoms with provenance, status, freshness and content hash.
4. Models propose only typed evidence IDs, rhetorical plan and bounded style choices.
5. Every sentence is typed (`fact`, `intent`, `courtesy`, `connective`) in a complete
   sentence ledger.
6. Strict factual clauses are rendered from canonical evidence or approved variants;
   unsupported, stale, incompatible, cross-company/contact/workspace facts fail closed.
7. Advisory model QA may warn but cannot override deterministic rejection.
8. Human edits create a new revision; factual edits require evidence.
9. Approval and pre-send gate bind/replay envelope, evidence, ledger, attachment and
   compiler/policy versions.
10. Creative free-text mode is review-only and cannot enter a send queue.
11. The product does not claim that models or sources are infallible; it may claim that
    unsupported propositions are blocked under the strict compiler contract only after
    acceptance gates pass.

## Consequences

- Agent creativity is constrained at the factual layer while style remains flexible.
- Data model and UI gain envelope, evidence, plan and sentence-ledger concepts.
- Generic/abstaining drafts are expected safe outcomes.
- Prompt/model changes require evaluation and controlled promotion.
- Human review remains required in the initial production policy.

## Rejected alternatives

- **Prompt-only “do not hallucinate”:** unenforceable.
- **Second LLM as judge:** probabilistic and correlated failure.
- **Confidence threshold:** cannot authorize missing evidence.
- **Post-send correction:** unacceptable for wrong-recipient/false-claim email.

## Exit criteria

The adversarial release corpus accepts zero unsupported propositions, cross-envelope
facts, stale evidence, or hard-gated alterations; every factual sentence is traceable;
creative mode cannot send; and pre-send replay independently verifies the exact
approved artifact.
# ADR-003: Agents propose; deterministic services execute

- **Status:** Accepted/implemented — invariant; target expanded by ADR-018/021
- **Defines:** agents propose; deterministic application services execute

## Context

LLMs are good at classification, summarization, and drafting — and bad at being
trusted with irreversible side effects. The dangerous failure mode of outreach
automation is not a bad sentence; it is an unauthorized send.

## Decision

Every agent emits a schema-validated proposal persisted as an `agent_run`
(request_id, input hash, model, prompt version, confidence, evidence, expiry).
Only deterministic services perform side effects: sending, scheduling,
suppression, sheet writes. Agents have no tools that mutate state, cannot set or
clear safety controls, cannot approve drafts, and cannot change identity, limits,
recipients, or claims.

## Consequences

- Every AI-influenced action is traceable to a specific model+prompt+input.
- The whole platform runs with `AUTOMAIL_LLM=off` (deterministic fallback) — a CI
  requirement, not a hope.
- QA verdicts are advisory to the policy engine and the human approver.

## Alternatives considered

A single autonomous "email agent" with tool access (rejected: un-auditable,
un-bounded); agents with limited write tools (rejected for MVP: boundary creep).

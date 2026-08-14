# ADR-001: Modular monolith with separate worker processes

- **Status:** Accepted (2026-08-14)
- **Implements:** ARCHITECTURE §6

## Context

Single user, hundreds–low thousands of contacts, ≤50 sends/day. The system needs
strong transactional consistency (send gate, suppression, idempotency) more than it
needs independent scaling.

## Decision

One codebase with explicit modules (api, domain, agents, providers, workers, sync,
observability), deployed as three local processes (`automail-api`,
`automail-worker`, `automail-sched`) sharing one PostgreSQL. No workflow engine, no
message broker, no microservices.

## Consequences

- Strong consistency and simple local development; end-to-end tests are easy.
- Module boundaries are enforced by package layout + import rules; the scheduler,
  provider adapters, LLM gateway, and sheets connector are designed behind
  interfaces so they *can* be extracted later with evidence.
- Long-running AI work never runs in request handlers — it is always queued.

## Alternatives considered

- **Workflow engine (Temporal):** excellent durability, but operational complexity
  and versioning burden are unjustified at this scale. Revisit at Phase 8.
- **Microservices + event bus:** distributed-consistency pain with zero benefit
  for one user.

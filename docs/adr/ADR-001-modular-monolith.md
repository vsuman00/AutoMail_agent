# ADR-001: Modular monolith with separate worker processes

- **Status:** Accepted/implemented — amended by ADR-019 and ADR-024
- **Implements:** ARCHITECTURE §6

## Context

The system needs strong transactional consistency (send gate, approval, evidence,
suppression, idempotency and reconciliation) more than independent service scaling.
The original implementation targeted one user and low volume; ADR-019 expands the
product target to self-hosted organizations/workspaces without changing this
transactional conclusion.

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
- Long-running research/model/send work must be queued in the target contract. Current
  synchronous campaign drafting is a documented implementation gap and cannot be
  treated as satisfying this ADR.

## Alternatives considered

- **Workflow engine (Temporal):** excellent durability, but operational complexity
  and versioning burden are unjustified without measured scale/ownership need. Revisit
  only when PostgreSQL/process-role evidence identifies a concrete bottleneck.
- **Microservices + event bus:** distributed-consistency pain with zero benefit
  for one user.

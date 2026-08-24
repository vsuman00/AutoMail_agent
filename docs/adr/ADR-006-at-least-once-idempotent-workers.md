# ADR-006: At-least-once workers with idempotent handlers

- **Status:** Accepted/implemented — partial runtime baseline
- **Defines:** current PostgreSQL job baseline and target runtime invariants

## Context

Exactly-once execution across a database and an external email API is not
achievable. The realistic choice is at-least-once delivery plus handlers that are
safe to run twice.

## Decision

Jobs live in a Postgres table claimed with `SELECT … FOR UPDATE SKIP LOCKED`
under a lease + visibility timeout. Every job carries a unique `idempotency_key`
(e.g. `initial:{outreach_id}`, `followup:{outreach_id}:{stage}`,
`sheet-sync:{doc}:{row}:{version}`); handlers check/insert idempotency records in
the same transaction as their state change. Attempts, first-seen, last-error,
retry-after, and correlation ids are recorded; exhaustion goes to a manual DLQ
whose replay re-enters policy checks.

## Consequences

- Duplicate delivery is a normal, tested case (acceptance criterion 1).
- Database-side effects are idempotent through unique constraints and state checks.
  External delivery is not claimed exactly once; stable identifiers and ADR-007
  reconciliation handle uncertain provider boundaries.
- Retry classes are explicit: transient infra yes; policy/unsubscribe/unknown
  provider outcome no (ADR-007).

## Alternatives considered

Redis/RabbitMQ (rejected for MVP: extra infra, $, another failure domain — the DB
is already here and free).

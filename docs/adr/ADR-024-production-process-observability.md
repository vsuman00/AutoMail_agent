# ADR-024: Production process and observability contract

- **Status:** Accepted target — partially implemented
- **Builds on:** ADR-001, ADR-006, ADR-007, ADR-011
- **Defines target:** ARCHITECTURE §§6/20 and OPERATIONS.md

## Context

Development inline work and an operator-started worker are useful locally, but safe
self-hosting requires explicit process roles, recurring-job ownership, health,
telemetry, graceful shutdown and recovery. A modular monolith does not mean one
production process.

## Decision

1. Package one codebase into `web`, `worker`, `scheduler`, migration and optional
   restricted research-fetcher roles.
2. The web role persists commands/operations and never owns long-running research,
   model or provider work.
3. PostgreSQL jobs remain default with leases, renewal, handler idempotency, versioned
   payloads, backoff, DLQ and per-workspace fairness.
4. Scheduler/inbound recurring work has durable identity, leader/lease, automatic
   bootstrap/repair and heartbeat.
5. Roles expose liveness, readiness, startup and authenticated deep health.
6. Use OpenTelemetry-compatible traces/metrics/logs with correlation and PII
   minimization/redaction.
7. Define reference SLIs/SLOs for queue lag, inbound/scheduler freshness,
   reconciliation, reply cancellation, safety regressions, backup and restore.
8. Production supports graceful shutdown, rolling-compatible migrations, backup/restore
   halt/reconciliation and documented runbooks.
9. PostgreSQL queue extraction requires measured operational evidence; do not adopt a
   broker/workflow engine solely for appearance.

## Consequences

- Worker/scheduler bootstrap and supervision become product features.
- Deployment artifacts include process-role configuration and health probes.
- Telemetry schema/cardinality/redaction and runbooks require ongoing ownership.
- High availability remains unclaimed until topology/failure gates pass.

## Rejected alternatives

- **Inline production jobs:** request timeout, duplicate and observability risk.
- **Immediate microservices/Temporal/Kafka:** disproportionate complexity without
  measured need.
- **Logs-only operations:** insufficient freshness, SLO and incident evidence.

## Exit criteria

Restart/recovery tests prove recurring work and idempotency; health/telemetry/runbooks
are verified; queue and provider failure scenarios meet configured objectives; and
production deployments do not use dev inline execution.
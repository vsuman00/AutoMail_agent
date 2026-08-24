# ADR-013: Transactional pre-send gate (single-transaction preflight)

- **Status:** Accepted/implemented — baseline; enterprise replay checks are target
- **Defines:** transactional pre-send command boundary; fixes historical TOCTOU finding P0-3

## Context

The original design listed pre-send checks (suppression, reply, rate limits, kill
switch) without specifying atomicity. Between "check passes" and "send," a reply
could arrive or the operator could halt — and the email would still go out.

## Decision

The send orchestrator performs **one database transaction** that: locks the
outreach row `FOR UPDATE`; verifies approval hash + expiry, absence of reply/DSN,
absence of active suppression, sheet-invalidation flag clear, identity healthy,
all `safety_control` scopes clear, campaign running, attachment scan clean;
consumes one token from each rate bucket (`UPDATE … WHERE tokens >= 1 RETURNING`);
inserts the `send_attempt` (unique idempotency key); transitions the state to
`SENDING`; writes the outbox row. Any failure rolls back everything. The provider
call happens only after commit.

**Current limitation:** the enterprise gate adds workspace/envelope/evidence/compiler and
actual attachment-bytes/hash/capability checks. Attachment metadata alone does not
satisfy this decision.

## Consequences

- The send-gate invariant (criterion 1/4/9) is race-free by construction.
- The gate snapshot (`gate_snapshot` jsonb) is stored for audit: we can prove
  exactly what was true when the send was authorized.
- Rate limiting is DB-enforced — concurrent workers cannot overshoot.

## Alternatives considered

Check-then-send in application code (rejected: TOCTOU); distributed lock around
provider call (rejected: long DB transactions over network calls).

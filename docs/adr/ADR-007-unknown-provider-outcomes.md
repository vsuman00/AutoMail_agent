# ADR-007: Unknown provider outcomes reconcile, never blind-retry

- **Status:** Accepted/implemented — invariant; runtime reconciliation is `PARTIAL`
- **Defines:** unknown provider outcomes reconcile and never blind-retry

## Context

A worker can crash or time out *after* Gmail accepted a message but before the
response was recorded. Re-submitting in that state is how duplicate recruiter
emails happen — the single most embarrassing failure this system can have.

## Decision

`PROVIDER_OUTCOME_UNKNOWN` is a first-class outreach state and `timeout_unknown` a
first-class `send_attempt` result. A reconcile job resolves it by searching the
Sent folder for our stable, pre-generated RFC `Message-ID` (and by provider
message id when present). A retry is permitted **only** when reconciliation
confirms nothing was accepted. Automatic retries are forbidden while the outcome
is unknown.

## Consequences

- Crash-after-submit is a rehearsed failure test, not a mystery (Gate 2).
- Reconciliation requires the stable Message-ID generated before submission and
  stored on the outreach row.
- Operators see unknown outcomes as a metric and an alert, not a log line.

## Alternatives considered

Retry-on-timeout with provider idempotency keys only (rejected: Gmail has no
send-idempotency; Message-ID search is the reconciliation anchor).

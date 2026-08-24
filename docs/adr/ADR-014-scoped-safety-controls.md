# ADR-014: Scoped safety controls (kill-switch model)

- **Status:** Accepted/implemented — baseline; enterprise authorization/operations are target
- **Defines:** transactional scoped safety controls; fixes historical finding P0-4

## Context

"Kill switch" was a bullet point with no data model, no scope, and no rule about
who may clear it — an unchecked checkbox is not a safety system.

## Decision

A `safety_control` table with scopes `global > sending_identity > campaign`,
columns `halted, reason, set_by, set_at, cleared_by, cleared_at`. Rules:

1. Checked **inside** the send-gate transaction (ADR-013).
2. Humans set and clear via UI; every mutation is audited.
3. Automatic tripwires (provider auth failure, DSN bounce-rate spike, volume
   anomaly) may **set** a control but must notify and may never clear one.
4. Agents — including the operations assistant — can never set or clear controls.
5. Resuming after a global halt requires explicit confirmation; after a DB
   restore it additionally requires the provider/job/cursor reconciliation defined in
   `OPERATIONS.md`.

## Consequences

- Pause semantics are immediate and provable (criterion 9).
- The UI shows a single unambiguous halted state per scope.

## Alternatives considered

A config-file flag (rejected: not transactional, not auditable); per-campaign only
(rejected: insufficient for provider-level incidents).

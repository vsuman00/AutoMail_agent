# ADR-002: Platform database is the operational source of truth

- **Status:** Accepted/implemented — baseline; Sheets operations remain `PARTIAL`
- **Defines:** database operational authority and DECISIONS D16/D17

## Context

Google Sheets is the owner's familiar surface for contacts and status, but a
spreadsheet is mutable, shareable, and race-prone. Operational state living there
would be corruptible by a stray edit.

## Decision

PostgreSQL holds all operational state. Sheets is: import source, read-only-ish
dashboard (platform-owned columns), and a *configured* input surface for exactly
two things — `do_not_contact` flags and email corrections, both of which enter the
policy engine (suppression / re-validation) rather than mutating state directly.
A per-column authority matrix is stored per document; conflicts quarantine, never
auto-resolve.

## Consequences

- A sheet outage or edit can never lose or corrupt platform state
  (acceptance criterion 7).
- Sync conflicts require a resolution UI and audit events.
- Campaign membership is snapshotted at approval so later sheet edits cannot
  silently change an approved campaign.

## Alternatives considered

Sheet-as-source-of-truth (rejected: races, no transactions); two-way free sync
(rejected: silent overwrites).

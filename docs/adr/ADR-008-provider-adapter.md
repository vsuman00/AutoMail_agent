# ADR-008: Provider adapter interface; campaign logic is provider-agnostic

- **Status:** Accepted (2026-08-14) — refined by ADR-011
- **Implements:** ARCHITECTURE §14

## Context

Email providers differ wildly in threading, events, quotas, and errors. Embedding
Gmail specifics in campaign logic would make the fake adapter (dev), the Gmail
adapter (prod), and any future provider mutually inconsistent.

## Decision

All provider interaction goes through a small interface: `connect,
validate_connection, send, send_in_thread, fetch_inbound(cursor), parse_dsn,
classify_error, get_limits, disconnect`. Provider responses are normalized into
platform events and a normalized error map (auth / permission / rate-limit /
temporary / permanent / invalid-recipient / unknown). Campaign, policy, and
scheduler code never import provider SDKs.

## Consequences

- Dev uses a fake adapter that simulates accept/timeout/DSN — acceptance
  criterion 11 is testable.
- A second real provider (e.g. Microsoft Graph) is an additive adapter, not a
  refactor.
- Contract tests pin adapter behavior against recorded responses.

## Alternatives considered

Direct SDK calls in services (rejected: untestable, unswappable).

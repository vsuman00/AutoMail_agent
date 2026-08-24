# ADR-008: Versioned email-provider capability contract

- **Status:** Accepted/implemented — baseline; contract expansion is target
- **Refined by:** ADR-011, ADR-024
- **Implements:** provider boundary in ARCHITECTURE §§6, 14, 21

## Context

Email providers differ in threading, attachment limits, inbound cursors, delivery
signals, quotas, errors and reconciliation. Earlier ADR text described a larger
interface than the actual Python protocols. Documentation and code must distinguish the
current minimal contract from the target service-provider interface.

## Decision

### Baseline contract

The existing reference boundary normalizes:

- submit a `ProviderMessage` with an idempotency key;
- accepted/rejected/retryable/timeout result;
- inbound cursor and fetch;
- sent-message reconciliation by stable RFC Message-ID;
- provider thread and normalized inbound message metadata.

Campaign/domain code does not import provider SDKs.

### Target versioned capability contract

Adapters declare contract version and capabilities:

```text
send_text, send_attachment, threading, inbound_poll,
reconcile_sent, dsn, delivery_events, unsubscribe_header, limits
```

The target SPI defines:

- connection validation and account identity;
- message/attachment limits and supported MIME types;
- submit/threading with stable platform idempotency/reconciliation anchors;
- cursor semantics, expiry and backfill;
- normalized provider/error taxonomy;
- timeout, retry-after and unknown-outcome behavior;
- provider metadata privacy/retention;
- lifecycle/disconnect behavior;
- contract-test fixtures and supported adapter/core versions.

A missing capability blocks the feature; the platform must not simulate attachment or
delivery support through metadata alone.

Third-party adapters are in-tree/trusted initially. Untrusted in-process plugin loading
is not supported; future extension isolation/signing/capability policy needs a separate
ADR.

## Consequences

- The fake provider implements the same advertised capabilities and failure semantics.
- Gmail remains the reference implementation; another provider is additive only after
  passing contract and reconciliation tests.
- Provider capability is visible to policy/UI and included in readiness.
- DSN parsing is an event-decoding capability, not a universal delivery guarantee.

## Rejected alternatives

- Direct SDK calls in application services.
- An aspirational interface documented as if implemented.
- Treating provider acceptance as delivery.

## Exit criteria

The Python protocol and ADR match; capabilities are negotiated; text, attachment,
threading, inbound and reconciliation contract tests pass for each claimed adapter;
and unsupported capabilities are blocked in policy/UI.
# Provider and Extension Architecture

**Status:** Baseline adapters exist; versioned SPI/plugin ecosystem is target

## Principles

- Domain policy is provider-independent.
- Capabilities are explicit; unsupported behavior is blocked.
- Provider acceptance is not delivery.
- Third-party code is not trusted merely because it implements a Python protocol.
- Core versions and adapter contract versions have a published compatibility matrix.

## Adapter families

- email send/inbound provider;
- spreadsheet/contact source;
- model provider;
- secrets provider;
- encrypted blob/object storage;
- identity provider integration;
- telemetry exporter;
- research source/fetch policy.

## Capability manifest

An adapter declares name/version, contract version, core version range, capabilities,
configuration schema, secret requirements, network destinations, data classes/region,
limits, health behavior and contract-test result.

Email capabilities include text, attachment, threading, inbound cursor, reconcile,
DSN/delivery events, unsubscribe headers and limit discovery. UI/policy expose only
capabilities the configured adapter proves.

## Error and idempotency contract

Normalize stable classes: auth, permission, configuration, invalid recipient/input,
rate limit/retry-after, temporary provider, permanent provider, timeout/unknown.
Submission receives a platform idempotency/reconciliation anchor. Unknown outcome must
support reconciliation or remain operator-visible; it is never blind-retried.

## Registration and trust

Initial supported adapters are in-tree and released with core. A future external
mechanism requires:

- explicit install/allowlist and compatibility verification;
- signed/checksummed package policy and dependency/license review;
- isolated process/container for untrusted or broad-authority adapters;
- least secrets/database/network authority;
- configuration validation and redacted diagnostics;
- contract/security/failure tests;
- disable/rollback/quarantine path.

Arbitrary Python entry-point loading inside web/worker is not an enterprise plugin
boundary.

## Contract tests

Each capability tests success, limits, invalid input, auth failure, rate limit,
timeout, partial/unknown outcome, idempotent replay, reconciliation, redaction,
cancellation/shutdown and provider-specific cursor/thread behavior. Fake adapters must
simulate the same normalized semantics.

## Versioning

Breaking contract/capability semantics increment major SPI version. Core provides a
deprecation window for stable supported adapters. Adapter metadata and exact version
are included in audit/support/release evidence.

## Contribution

Provider contributions need synthetic/recorded sanitized fixtures, no embedded
credentials, threat/privacy analysis, provider terms review, maintenance owner and
compatibility gate. An additive adapter is not accepted if it bypasses policy,
approval, suppression, grounding or audit.
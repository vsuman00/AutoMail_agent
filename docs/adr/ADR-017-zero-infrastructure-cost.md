# ADR-017: Zero-infrastructure-cost constraint

- **Status:** Accepted/implemented — community option; amended by ADR-019/023
- **Implements:** community deployment option

## Context

Owner directive: everything must be free except, optionally, LLM API usage. The
tool is personal and runs on the owner's Mac.

## Decision

The community/local profile must be able to run with **$0 required third-party
infrastructure subscription**. This does not mean zero total cost: operator hardware,
electricity, connectivity, maintenance time, backups, provider quotas/account risk and
optional model/enterprise services remain the operator's responsibility. Enterprise
self-hosted deployments may use paid managed infrastructure, identity, secrets,
storage, telemetry or models selected by the operator:

- Gmail API + Sheets API free tiers; no paid email-verification vendor (syntax +
  MX + disposable blocklist only, DECISIONS D22); no transactional email service.
- Local PostgreSQL (data + queue + outbox); local encrypted file storage for
  resumes; macOS Keychain for secrets; structured logs + built-in HTMX dashboard
  instead of paid observability.
- No public endpoint (ADR-011) — no tunnel, no hosting bill, no domain purchase.
- No paid DNS/domain dependency: consumer `@gmail.com` is the sending identity.

The default distribution must not require a paid SaaS dependency for its core
workflow. Adding a required paid dependency needs an ADR and community-impact review;
optional enterprise adapters remain operator choices.

## Consequences

- Design pressure toward simplicity (polling over push and database queue/outbox).
  The current canonical Next.js UI adds a Node build obligation; the secondary
  Jinja/HTMX surface does not remove that release responsibility.
- Paid upgrade paths (Workspace + Postmaster Tools, hosted deployment) are
  documented but excluded from the default build.

## Alternatives considered

Free tiers of hosted platforms (rejected as default: opaque limits, card-on-file
requirements, and they violate "runs locally, owns its data").

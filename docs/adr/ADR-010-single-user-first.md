# ADR-010: Single-user first; multi-user only after operational proof

- **Status:** Superseded — by ADR-019
- **Historical scope:** personal single-user baseline
- **Historical decision:** original D1; no longer governs target architecture

## Context

The owner wants a personal job-search tool now and may open it to others later,
only after every feature is tested in real personal use. Multi-tenancy changes
the threat model (isolation, authz, quotas, billing, data residency) and the
compliance posture.

## Decision

Build for exactly one owner + one mailbox. Keep future-proofing only where it is
nearly free: `user_account` table with role enum from day one, `user_id` tenancy
column on contact-domain tables, provider connections modeled generically. Any
multi-user work requires a **separate security and compliance review** before it
starts. ADR-019/020 now supersede this historical sequence.

## Consequences (historical)

- The local baseline shipped faster with one API token and owner.
- The assumption that scattered `user_id` columns avoided later re-rooting was too
  weak: global/first-row queries, jobs, audit, integrations and encryption still need
  an explicit workspace boundary.
- ADR-019/020 now govern the self-hosted-first, workspace-scoped target. Hosted SaaS
  remains deferred.

## Alternatives considered

Multi-tenant from day one (rejected: weeks of unused complexity and new risk
before the single-user flow is even proven).

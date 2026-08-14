# ADR-010: Single-user first; multi-user only after operational proof

- **Status:** Accepted (2026-08-14)
- **Implements:** DECISIONS D1; IMPLEMENTATION_PLAN Phase 7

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
starts (Phase 7).

## Consequences

- No tenant plumbing slows Phases 0–6; schema never needs re-rooting later.
- Access control is a local API token + OS user; RBAC is modeled, enforced
  progressively.
- SaaS scope creep is structurally blocked by this ADR.

## Alternatives considered

Multi-tenant from day one (rejected: weeks of unused complexity and new risk
before the single-user flow is even proven).

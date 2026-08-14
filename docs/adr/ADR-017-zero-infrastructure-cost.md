# ADR-017: Zero-infrastructure-cost constraint

- **Status:** Accepted (2026-08-14)
- **Implements:** DECISIONS D9; ARCHITECTURE §5

## Context

Owner directive: everything must be free except, optionally, LLM API usage. The
tool is personal and runs on the owner's Mac.

## Decision

The platform must run with **$0 recurring infrastructure**:

- Gmail API + Sheets API free tiers; no paid email-verification vendor (syntax +
  MX + disposable blocklist only, DECISIONS D22); no transactional email service.
- Local PostgreSQL (data + queue + outbox); local encrypted file storage for
  resumes; macOS Keychain for secrets; structured logs + built-in HTMX dashboard
  instead of paid observability.
- No public endpoint (ADR-011) — no tunnel, no hosting bill, no domain purchase.
- No paid DNS/domain dependency: consumer `@gmail.com` is the sending identity.

Any future component with a recurring cost requires an ADR amendment and explicit
owner approval before adoption.

## Consequences

- Design pressure toward simplicity (polling over push, DB-as-queue, HTMX over
  SPA) — all compatible with the scale target.
- Paid upgrade paths (Workspace + Postmaster Tools, hosted deployment) are
  documented but excluded from the default build.

## Alternatives considered

Free tiers of hosted platforms (rejected as default: opaque limits, card-on-file
requirements, and they violate "runs locally, owns its data").

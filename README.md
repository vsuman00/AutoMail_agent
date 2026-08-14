# AutoMail — Policy-Controlled Recruiter Outreach Platform

> **Status: Design phase.** The deliverables right now are the architecture, ADRs,
> data model, and implementation plan under `docs/`. No application code exists yet.

AutoMail is a **single-user, policy-controlled outreach workflow system** for a
candidate's own job search. AI agents assist with matching, drafting, and reply
classification — but humans and deterministic services control identity, eligibility,
approval, sending, suppression, and follow-ups.

## Core invariant

> No email is sent unless it is eligible, policy-approved, linked to an immutable
> approved draft, within rate limits, not suppressed, and the safety controls are clear.

## Design commitments

- **Personal tool first** — one candidate, one Gmail mailbox. Multi-user only after
  the single-user flow is operationally proven (Phase 7+, separate review).
- **$0 infrastructure** — Gmail API, Google Sheets API, local PostgreSQL, local
  encrypted storage. The only permitted spend is LLM API usage, and even that
  defaults to a free tier behind a hard budget circuit breaker.
- **Real agents, not stubs** — drafting and QA agents verify every candidate claim
  against a user-confirmed claim registry, verify every link against an allowlist,
  and validate recipient domains with free DNS MX checks. No paid verification vendors.
- **Compliance by construction** — CAN-SPAM footer linting, global suppression,
  GDPR Art. 21 objection handling, jurisdiction policy matrix, append-only audit.

## Documentation index

| Document | Purpose |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Full system architecture (revised, all review findings applied) |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | Complete PostgreSQL schema: tables, columns, constraints |
| [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) | Phased plan with tasks, exit criteria, risk register |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Locked product decisions + remaining open decisions |
| [docs/adr/](docs/adr/) | 18 Architecture Decision Records (ADR-001 … ADR-018) |

## Stack (locked)

Python 3.12+ · FastAPI · PostgreSQL 16 · SQLAlchemy 2 + Alembic · Postgres job
table (SKIP LOCKED) — no Redis/Kafka · Gmail API · Google Sheets API · HTMX UI ·
LLM gateway (Gemini free tier default, Ollama offline option, paid providers optional)

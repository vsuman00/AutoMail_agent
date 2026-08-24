# ADR-012: Technology stack and supported architecture

- **Status:** Accepted/implemented — baseline amended for Next.js and target adapters
- **Related:** ADR-001, ADR-017, ADR-019, ADR-024
- **Implements:** ARCHITECTURE §§6–7

## Context

The implementation uses Python/FastAPI/PostgreSQL for the control and execution plane
and also contains a Next.js operator UI. Earlier wording claimed HTMX-only/no Node,
which no longer matched the repository. Community operation should remain simple;
enterprise self-hosting requires portable adapters rather than macOS-only assumptions.

## Decision

| Layer | Baseline / target |
|---|---|
| Backend language | Python 3.12+ (tested versions published per release) |
| API | FastAPI + Pydantic; versioned REST/OpenAPI target |
| Primary operator UI | Next.js/React in `web/` |
| Secondary UI | Jinja2/HTMX local/legacy surface; maintenance/deprecation must be explicit |
| Database | PostgreSQL 16 reference |
| ORM/migrations | SQLAlchemy 2 async + Alembic |
| Queue/scheduler | PostgreSQL jobs/outbox/inbox with `SKIP LOCKED` |
| Email | versioned provider SPI; Gmail reference adapter; MIME through stdlib/provider code |
| Sheets | versioned adapter; Google Sheets reference |
| LLM | governed gateway per ADR-018/021 |
| Research | restricted fetcher + evidence registry target |
| Authentication | local API-token baseline; OIDC/session/service-account target |
| Secrets/crypto | keyring/Fernet baseline; secrets provider + envelope rotation target |
| Blob storage | local encrypted files baseline; versioned storage adapter target |
| Telemetry | structured logs/metrics baseline; OpenTelemetry-compatible target |
| Tests | pytest + PostgreSQL integration/failure/security/agent suites; frontend build/test target |
| Quality | Ruff, mypy, frontend lint/type/build, migration checks |

The modular monolith is deployed as separate web, worker and scheduler roles in
production. Development inline jobs are not production topology.

## Consequences

- Node and frontend build/security are part of CI/release responsibilities.
- Two UIs create drift risk; Next.js is canonical, and Jinja/HTMX must be explicitly
  maintained for local operations or deprecated.
- PostgreSQL remains the consistency/queue center until measured evidence supports
  extraction.
- Community adapters preserve low-cost local operation; enterprise adapters add
  portability without changing domain policy.
- One database backup does not cover external/local blob files; DR covers both.

## Alternatives considered

- **HTMX-only:** simpler build, but does not match the current primary UI investment.
- **Immediate microservices/broker:** adds distributed failure modes without solving
  current correctness and operations gaps.
- **Cloud-only managed dependencies:** rejected as default because self-hosted data
  ownership and offline/community operation are product requirements.

## Exit criteria

The supported-version matrix is published; backend and frontend build/test in release
CI; process/container and migration contracts are tested; and documentation no longer
claims absent technology or unsupported deployment behavior.
# ADR-012: Technology stack

- **Status:** Accepted (2026-08-14)
- **Implements:** DECISIONS D2/D3/D4/D9

## Context

Owner directive: Python + FastAPI + PostgreSQL; everything free except optional
LLM spend; runs locally on macOS.

## Decision

| Layer | Choice |
|---|---|
| Language | Python 3.12+ |
| API / UI | FastAPI + Jinja2 + HTMX (no JS build step) |
| DB | PostgreSQL 16 (Homebrew service or Docker) |
| ORM / migrations | SQLAlchemy 2 (async) + Alembic |
| Queue / scheduler | Postgres `job` table, `FOR UPDATE SKIP LOCKED` |
| Validation | Pydantic v2 (incl. LLM structured outputs) |
| Email | `google-api-python-client` (Gmail), raw MIME via stdlib `email` |
| Sheets | `google-api-python-client` (Sheets v4) |
| DNS checks | `dnspython` (MX only; no SMTP probing) |
| Crypto | `cryptography` Fernet; keys via `keyring` (macOS Keychain) |
| LLM | gateway per ADR-018 (Gemini free default / Ollama / paid opt-in) |
| Tests | pytest, pytest-asyncio, freezegun, httpx mocks |
| Quality | ruff, mypy (strict on changed modules), pre-commit, GitHub Actions free tier |
| Optional | ClamAV (attachment scan), Ollama (offline LLM) |

## Consequences

- Zero recurring cost; every component is replaceable behind an interface.
- No Redis, no Node, no build pipeline, no paid services.
- Postgres doubles as queue and outbox — one backup covers everything.

## Alternatives considered

Node/NestJS or Go (owner preference for Python settled it); Celery+Redis (extra
infra for zero gain at this scale).

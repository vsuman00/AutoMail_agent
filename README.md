<div align="center">

# ✉️ AutoMail

**Policy-controlled recruiter outreach for self-hosted, evidence-grounded workflows.**

AI proposes; deterministic services and human reviewers control what may be sent.

[![Python](https://img.shields.io/badge/Python-3.12+-blue.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16+-black.svg?style=flat-square&logo=next.js&logoColor=white)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791.svg?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)

[Status](docs/ENTERPRISE_READINESS.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Agent Safety](docs/AGENT_SAFETY.md) · [Plan](docs/IMPLEMENTATION_PLAN.md) ·
[Security](SECURITY.md)

</div>

---

## Project status

AutoMail is **pre-1.0**. The repository contains a substantial single-user/local
baseline and a documented enterprise target. It is not yet an enterprise-supported,
high-availability, multi-tenant or hosted SaaS product.

Important current limitations include:

- strict sentence-complete grounding is a target, not a shipped guarantee;
- controlled company research/evidence is not complete;
- PDF attachment delivery is hash-bound and requires an explicit scanner attestation;
  live provider delivery proof remains incomplete;
- recurring scheduler/inbound bootstrap and production operations need hardening;
- campaign preparation currently has synchronous/all-contact paths that must be
  replaced by explicit asynchronous batches;
- enterprise OIDC, complete RBAC/workspace enforcement, secrets/rotation and OTel are
  targets;
- no root LICENSE has been selected, so the repository is not yet legally distributed
  as open source.

See [Enterprise Readiness](docs/ENTERPRISE_READINESS.md) for the authoritative
implemented/partial/target/deferred/blocked matrix.

## Product direction

AutoMail is designed as a **self-hosted-first** platform intended to become open source
once the owner selects a root license. Its target has SaaS-ready ownership boundaries;
hosted SaaS itself is deferred.

The intended workflow is:

```text
manual / paste / CSV / XLSX / Google Sheets recruiter intake
  -> validation, provenance, suppression and policy
  -> company and target-role resolution
  -> controlled public-source research and evidence
  -> strict grounded message plan and sentence ledger
  -> human review and immutable approval
  -> idempotent transactional Gmail send
  -> observable reply/bounce-aware follow-up cancellation
```

The enforceable AI target is not “the model never hallucinates.” It is:

> Strict mode blocks unsupported factual propositions from approval and sending when
> they are not compiled from active, scope-compatible evidence bound to the exact
> recipient and draft.

Sources and human-entered data can still be wrong; evidence remains reviewable.

## Existing baseline capability summary

Status terms below follow
[Enterprise Readiness](docs/ENTERPRISE_READINESS.md); a baseline does not include its
enterprise target guarantees.

| Capability | Current status |
|---|---|
| FastAPI/PostgreSQL modular monolith and SQLAlchemy/Alembic schema | `IMPLEMENTED` baseline |
| PostgreSQL lease/backoff/DLQ runner | `PARTIAL` — renewal/reclaim/heartbeats/recurring bootstrap remain |
| Gmail/fake provider and Message-ID reconciliation seams | `PARTIAL` — attachment capability and production outcome rehearsal remain |
| Content-hash approval for initial drafts | `IMPLEMENTED` initial baseline; revision/follow-up binding is incomplete |
| Transactional pre-send, suppression, rate and safety checks | `IMPLEMENTED` baseline; workspace/evidence/attachment replay is target |
| Candidate claim registry and deterministic QA | `IMPLEMENTED` baseline; complete proposition grounding is target |
| CSV/XLSX intake | `IMPLEMENTED` baseline |
| Google Sheets connector/sync/conflict model | `PARTIAL` — enterprise credentials and recurring operations remain |
| Inbound/reply/DSN/follow-up state logic | `PARTIAL` — durable polling/bootstrap and full staged workflow remain |
| Next.js and Jinja/HTMX operator surfaces | `PARTIAL` — canonical enterprise review workflow is target |
| Local Fernet/keyring/backup utilities | `PARTIAL` local baseline; rotation/external secrets/blob-consistent DR is target |
| Unit and PostgreSQL-skippable integration/failure/security/prompt suites | `PARTIAL` evidence — CI now defines mandatory profiles and unexpected-skip enforcement; hosted release evidence remains |

Version-specific proof and limitations belong in the readiness matrix and release
evidence, not in a static test-count badge.

## Enterprise target

The approved target adds:

- organization/workspace/principal/membership ownership;
- OIDC, capability RBAC, service accounts and PostgreSQL RLS defense in depth;
- secrets-provider and per-workspace envelope-encryption/key-rotation contracts;
- Recruiter Directory with manual, paste, file and Sheets intake;
- restricted research fetcher, immutable source snapshots and evidence atoms;
- strict Grounded Message Compiler and complete sentence ledger;
- versioned API/jobs/provider capabilities and durable async operations;
- separate web/worker/scheduler production roles and recurring-job repair;
- OpenTelemetry, SLO signals, runbooks, tested backups/restores/upgrades;
- reproducible release CI, SBOM, scanning, signing/provenance and OSS governance.

Read [Architecture](docs/ARCHITECTURE.md), [Agent Safety](docs/AGENT_SAFETY.md),
[Threat Model](docs/THREAT_MODEL.md), and [Operations](docs/OPERATIONS.md).

## Development quickstart

### Prerequisites

- Python 3.12+
- Node.js/npm compatible with `web/package-lock.json`
- Docker and Docker Compose for PostgreSQL
- macOS or Linux development environment

### Bootstrap

```bash
git clone https://github.com/your-username/automail.git
cd automail
make bootstrap
```

### Run development surfaces

```bash
# Terminal 1 — database + FastAPI development server
make dev

# Terminal 2 — Next.js operator UI
make web
```

Open `http://localhost:3000`.

Development uses fake send/Sheets providers by default. Do not configure real recipient
sending in development.

### Optional local profile data

```bash
.venv/bin/python scripts/clean_data.py \
  --confirm CLEAN-LOCAL-DATA \
  --email "your_email@gmail.com" \
  --name "Your Full Name" \
  --address "City, Country" \
  --headline "Software Engineer | Backend & AI" \
  --links "https://example.com/your-reviewed-resume"
```

The cleanup command refuses production, remote hosts, and any database other than
the local `automail_dev` database. You can also leave it empty and add or edit sending
identities from **Settings → Sending Identities**.

An allowlisted link is the truthful current path until PDF attachment transport passes
its end-to-end gate.

## Repository layout

```text
app/                  FastAPI/domain/services/agents/providers/workers/database
web/                  primary Next.js operator UI
docs/                 architecture, safety, data model, operations, plan and ADRs
alembic/               PostgreSQL schema migrations
scripts/               bootstrap, seed, backup, restore and maintenance utilities
tests/                 unit/integration/failure/security/agent regression tests
graphify-out/          generated local architecture graph artifacts (when present)
```

## Quality commands

```bash
make test
make lint
make typecheck
make backup
make restore-drill
```

The enterprise plan adds mandatory frontend build/test, migration compatibility,
security/agent release profiles and supply-chain evidence. A local green test count is
not by itself production proof.

## Safety rules for development

- Use synthetic contacts and fake providers.
- Staging real-provider tests use only explicitly allowlisted inboxes controlled by
  the tester.
- Never commit credentials, recruiter/candidate PII, resumes, inbox bodies or model
  provider secrets.
- Never bypass suppression, approval, environment or send gates for convenience.
- Agent/prompt changes need regression and adversarial evidence.
- Report security issues privately according to [SECURITY.md](SECURITY.md).

## Documentation map

| Document | Purpose |
|---|---|
| [Enterprise Readiness](docs/ENTERPRISE_READINESS.md) | current vs target capability truth |
| [Architecture](docs/ARCHITECTURE.md) | authoritative system/product architecture |
| [Agent Safety](docs/AGENT_SAFETY.md) | grounding, model governance, evaluation |
| [Data Model](docs/DATA_MODEL.md) | baseline schema and target migrations |
| [Threat Model](docs/THREAT_MODEL.md) | assets, boundaries, threats and controls |
| [Operations](docs/OPERATIONS.md) | topology, telemetry, SLOs, backup and release |
| [Decisions](docs/DECISIONS.md) | locked and open product decisions |
| [Implementation Plan](docs/IMPLEMENTATION_PLAN.md) | phased code plan and hard gates |
| [ADRs](docs/adr/) | architectural rationale and supersession |
| [Setup Guide](docs/SETUP_GUIDE.md) | current local setup/operation |

## Contributing, governance and support

Read [CONTRIBUTING.md](CONTRIBUTING.md), [GOVERNANCE.md](GOVERNANCE.md),
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [SUPPORT.md](SUPPORT.md), and
[SECURITY.md](SECURITY.md).

A root license and contribution attestation are open decisions. External contribution
rights/process must not be assumed until those are resolved.

## Guiding philosophy

> High-conviction outreach is not a mass-spam numbers game. It should be truthful,
> relevant, reviewable, respectful and operationally safe.

# Enterprise Readiness and Capability Status

**Status:** Normative product-status reference

**Target:** open-source, self-hosted first; SaaS-ready by explicit boundaries
**Rule:** a documented target is not an implemented capability.

## 1. Status vocabulary

| Status | Meaning |
|---|---|
| `IMPLEMENTED` | Present in the repository and covered by the stated test profile. |
| `PARTIAL` | A useful path exists, but one or more documented guarantees or operator workflows are missing. |
| `TARGET` | Approved architecture; code is not complete. |
| `DEFERRED` | Deliberately outside the current release. |
| `BLOCKED` | Requires an owner/legal/security decision before implementation or release. |

Every capability/release/product surface uses these terms. ADR lifecycle states
(`Proposed`, `Accepted target`, `Accepted/implemented`, `Deprecated`, `Superseded`,
`Rejected`) are a separate decision vocabulary defined in `GOVERNANCE.md`; they do not
indicate capability readiness. Marketing language such as “zero hallucination,”
“enterprise-grade,” “compliant,” or “high availability” is forbidden unless its release
gate is satisfied and linked.

## 2. Current baseline

| Capability | Status | Evidence / limitation |
|---|---|---|
| FastAPI modular monolith | `IMPLEMENTED` | API, services, domain, providers, workers, and observability packages exist. |
| PostgreSQL data model and migrations | `IMPLEMENTED` | Alembic migrations and SQLAlchemy models exist. |
| PostgreSQL job runner | `PARTIAL` | Lease/backoff/DLQ plus lease renewal, expired-lease reclaim, graceful shutdown, worker heartbeats and recurring-beat bootstrap/materialization exist; HA operations and per-workspace fairness remain. |
| Gmail send adapter | `PARTIAL` | Text send/reconcile/threading paths exist; reviewed PDF delivery now requires scanner attestation, but live mailbox proof remains. |
| Gmail inbound/reply cancellation | `PARTIAL` | Matching/cancellation logic exists; durable poll beat is seeded but paused by default and production rehearsal remains. |
| CSV/XLSX import | `IMPLEMENTED` | Mapping, validation, deduplication, and quarantine exist. |
| Google Sheets synchronization | `PARTIAL` | Connector/sync/conflict model exists; enterprise credential and operational model is incomplete. |
| Manual recruiter intake | `PARTIAL` | Shared manual/paste API importer exists; browser evidence and complete review UX remain. |
| Immutable draft approval | `IMPLEMENTED` for initial drafts | Follow-up approval and human edit revision workflow are incomplete. |
| Transactional pre-send gate | `IMPLEMENTED` baseline | Enterprise tenant, policy-bundle, attachment, and evidence-envelope checks are targets. |
| Candidate claim registry | `IMPLEMENTED` baseline | Sentence-complete proposition coverage is not implemented. |
| Durable operation resources | `IMPLEMENTED` baseline | `operation` table, stable error codes, idempotent creation and workspace-scoped `/api/v1/operations`; producers of long-running work still report progress ad hoc. |
| Explicit campaign batches | `IMPLEMENTED` baseline | `campaign_batch`/membership tables with explicit-selection validation in `campaign_service.create_batch`; UI selection flow is a target. |
| Absolute “zero hallucination” claim | `BLOCKED` | Inherently overbroad: models/sources can be wrong; only the strict bounded compiler guarantee may be evaluated. |
| Strict Grounded Message Compiler | `TARGET` | Defined in AGENT_SAFETY.md and ADR-021. |
| Controlled company research | `TARGET` | Source policy, safe fetcher, snapshots, evidence facts, and UI are not complete. |
| Recruiter Directory | `TARGET` | Manual/paste/Sheet/file intake and per-row operations are planned. |
| Single local API-token auth | `IMPLEMENTED` | Appropriate only for local/community deployment; resolves to the local owner principal + default workspace context, not enterprise identity. |
| OIDC/RBAC/service accounts | `TARGET` | RBAC catalog (role/permission/membership) is implemented; OIDC login, session table and enforcement across all commands are not. |
| Organization/workspace isolation | `PARTIAL` | Tenancy schema (org/workspace/principal/RBAC) implemented and seeded; tenant-owned tables carry backfilled `workspace_id` with scoped queries/context; NOT NULL enforcement and full command-path scoping remain. |
| PostgreSQL RLS defense in depth | `TARGET` | Not implemented. |
| Per-workspace envelope encryption/key rotation | `TARGET` | Current single Fernet key is local baseline only; no enterprise provider or rotation implementation. |
| OpenTelemetry | `TARGET` | Current metrics/logging are useful but not an enterprise telemetry contract. |
| High availability | `DEFERRED` | No HA claim until deployment and failure gates pass. |
| Kubernetes deployment | `DEFERRED` | Reference container deployment comes first. |
| Hosted multi-tenant SaaS | `DEFERRED` | Requires separate security, privacy, billing, and operations approval. |
| Open-source distribution | `BLOCKED` | No root LICENSE is present; license choice is an owner/legal decision. |

The 2026-08-29 stabilization pass additionally verified the local baseline with 346
backend tests, clean migration replay, backend lint/typecheck, frontend lint/build,
and a reference Docker image build. These checks do not satisfy live Gmail, browser,
OIDC, RLS, scanner-provider, restore-archive, telemetry, or independent-security
release evidence.

## 3. Supported deployment profiles

### 3.1 Community development

- local API/web processes;
- local PostgreSQL;
- fake providers by default;
- optional macOS Keychain and local LLM;
- no availability or enterprise identity claim.

### 3.2 Community production (`TARGET`)

- one self-hosted organization/workspace;
- API, web, worker, and scheduler as separate processes/containers;
- PostgreSQL 16 with managed backups;
- reverse proxy with TLS;
- local bootstrap admin plus scoped API token during transition;
- Gmail/Sheets and approved LLM credentials via a secrets provider;
- operator-run upgrades and documented rollback.

### 3.3 Enterprise self-hosted (`TARGET`)

- one or more workspaces inside one customer-controlled installation;
- OIDC SSO, RBAC, service accounts, audit export, secrets-manager integration;
- external PostgreSQL, object storage, OpenTelemetry, backup/restore automation;
- configurable retention, egress policy, model policy, and data residency controls;
- supportable version/upgrade matrix.

### 3.4 Hosted SaaS (`DEFERRED`)

The domain model and request context must be SaaS-ready, but this repository does not
claim hosted multi-tenancy. SaaS requires independent threat modeling, tenant load and
isolation tests, privacy/legal review, abuse operations, billing/quotas, incident
response staffing, and an SRE operating model.

## 4. Enterprise release gates

A release may use the label **enterprise-ready** only when all applicable gates pass:

1. all tenant-owned rows are workspace-scoped and cross-workspace tests pass;
2. production authentication uses OIDC or an approved equivalent; authorization is
   enforced server-side for every command/query;
3. strict grounded generation rejects unsupported propositions and cross-record facts;
4. the exact reviewed attachment/link reaches an allowlisted mailbox;
5. recurring inbox polling and scheduler heartbeats recover after restart;
6. backup restore meets the documented RPO/RTO and sending remains halted until
   reconciliation;
7. OpenTelemetry traces, metrics, logs, redaction, and alert runbooks are verified;
8. dependency, secret, SAST, container, migration, and SBOM checks pass;
9. the upgrade/rollback test succeeds from every supported prior minor release;
10. the security policy, supported-versions policy, license, contribution guide, and
    vulnerability-reporting channel are published;
11. no integration or security test is silently skipped in the release profile;
12. the product UI and API expose capability status instead of implying unavailable
    guarantees.

## 5. Non-claims

Until the corresponding gates pass, the project does not claim:

- perfect truth or mathematically infallible AI;
- legal compliance in every jurisdiction;
- guaranteed inbox placement or delivery;
- zero data loss;
- high availability;
- SOC 2, ISO 27001, HIPAA, GDPR, or other certification/compliance;
- safe unrestricted scraping or people enrichment;
- safe multi-tenant hosting;
- open-source licensing merely because source code is visible.

## 6. Evidence required per release

Each release candidate should publish or retain:

- commit and artifact digests;
- migration plan and rollback result;
- test profile summary, including skipped tests;
- prompt/model/policy bundle versions and agent-evaluation report;
- SBOM and vulnerability scan result;
- backup/restore drill result;
- threat-model delta;
- known limitations and disabled capabilities;
- signed release artifacts once the supply-chain phase is implemented.

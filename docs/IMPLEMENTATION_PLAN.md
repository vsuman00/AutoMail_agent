# AutoMail Enterprise Implementation Plan

**Plan version:** 4.0

**Target:** open-source self-hosted first; enterprise self-hosted; SaaS-ready boundaries

**Current action:** the owner approved the recommended first code tranche; items
2–4 of it (tenancy schema + context, job-runner correctness, explicit batches +
operation resources) have landed behind migration `c3d4e5f6a7b8`. Remaining
phases stay documentation-only until individually approved.

**Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)

**Status truth:** [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md)

## 1. Planning rules

1. A checked task requires a linked commit/PR and objective evidence; documentation
   intent is not implementation.
2. Do not start a phase's dependent production behavior until its hard gate passes.
3. Security/correctness gates block schedule; deadlines do not waive them.
4. Model, prompt, policy and source changes follow release governance like code.
5. Database changes include forward migration, backfill, verification, compatibility
   and rollback/forward-fix plan.
6. Every side-effect handler has idempotency, failure and recovery tests.
7. Documentation/capability status changes in the same PR as behavior.
8. No real recipient is contacted by CI, development or unapproved staging tests.
9. No enterprise, open-source, HA, compliance or anti-hallucination claim precedes its
   gate.
10. Hosted SaaS remains a separate future program.

## 2. Release evidence model

Every phase gate produces:

- versioned requirements/ADR delta;
- migrations and compatibility result where applicable;
- unit/integration/failure/security/agent evaluation summary with skipped tests;
- threat-model delta;
- telemetry/runbook evidence;
- capability status update;
- known limitations;
- upgrade/restore evidence for release phases;
- review/approval record.

`pytest` count alone is not a release gate. The release profile names mandatory suites
and fails on unexpected skips.

## 3. Workstreams

| Workstream | Scope |
|---|---|
| W1 Product truth | status, claims, docs, license, support matrix |
| W2 Data/tenancy | organization/workspace, migrations, RLS, lifecycle |
| W3 Runtime | jobs, operations, scheduler, inbound, transport, recovery |
| W4 Agent safety | research, evidence, compiler, evaluation, voice |
| W5 Product UX/API | Recruiter Directory, async operations, review, versioned API |
| W6 Security | OIDC/RBAC, secrets/keys, threat controls, privacy |
| W7 Operations | deployment, OTel, SLOs, backups, upgrades, runbooks |
| W8 Open source | license, contribution/security/support/governance, release chain |

## Phase 0 — Documentation and architecture baseline

**Goal:** establish one credible target before code changes.

### Deliverables

- [x] Rewrite architecture for self-hosted-first/SaaS-ready boundaries.
- [x] Add authoritative enterprise capability/status vocabulary.
- [x] Define strict Grounded Message Compiler and honest safety claim.
- [x] Add enterprise threat model and production operations contract.
- [x] Extend data-model target for workspace, identity, evidence and operations.
- [x] Normalize product decisions and add ADR-019 through ADR-024.
- [x] Replace the old phase checklist with this gated plan.
- [ ] Owner reviews and approves architecture, priorities and open decisions.

### Gate 0

- Architecture, data model, decisions, ADRs and plan have no known contradiction.
- Implemented/partial/target/deferred/blocked are visible.
- Owner approves before application code work begins.

## Phase 1 — Release truth, repository hygiene and reproducible CI

**Goal:** make the repository's evidence trustworthy before changing safety-critical
behavior.

### Product/status

- [ ] Rewrite README to remove unsupported absolute claims and link status docs.
- [ ] Publish supported development/runtime version matrix.
- [ ] Decide O9 license and add root `LICENSE`.
- [ ] Add root `SECURITY.md`, `CONTRIBUTING.md`, `SUPPORT.md`, governance and code of
      conduct; choose DCO/CLA (O10).
- [ ] Add changelog and semantic-version/deprecation/support policy.

### Dependencies and CI

- [ ] Produce deterministic Python and Node dependency locks with update policy.
- [ ] CI backend: lint, format, strict typecheck, clean migration, unit, DB integration,
      failure, security, agent regression and upgrade fixtures.
- [ ] CI frontend: install from lock, lint, typecheck, test and production build.
- [ ] Fail release profile on unexpected skipped mandatory tests.
- [ ] Add secret, dependency, license and SAST scans.
- [ ] Generate SBOM; later release jobs sign artifacts/images/provenance.
- [ ] Pin/review CI action dependencies according to policy.
- [ ] Ensure tests use fake/allowlisted providers only.

### Gate 1

- Fresh clone builds deterministically on the supported matrix.
- PostgreSQL integration/migration/security/agent suites run in CI.
- README claims match capability status.
- License/governance blockers are resolved before calling the project open source.

## Phase 2 — Workspace ownership and migration foundation

**Goal:** establish the ownership root before adding new enterprise/product domains.

### Schema and migration

- [x] Add organization, workspace, principal, membership, role/permission and service
      credential tables per DATA_MODEL §11.
- [x] Seed one default organization/workspace for existing self-hosted data.
- [x] Add nullable workspace scope in expand step and backfill deterministically
      (migration `c3d4e5f6a7b8`; scoped queries/context in `app.services.tenancy`).
- [ ] Verify backfill completeness, then enforce non-null scope and scoped uniqueness
      once every command path passes an explicit workspace context.
- [ ] Add recipient/campaign/job/integration/audit ownership constraints.
- [ ] Define suppression scope and workspace-specific HMAC strategy.
- [ ] Add migration preflight, advisory lock, progress and failure recovery.
- [ ] Build prior-version fixtures and upgrade tests.

### Application boundary

- [ ] Introduce authenticated principal/workspace request context.
- [ ] Require workspace on application commands, queries and repositories.
- [ ] Remove normal global/`limit(1)` identity/configuration lookups.
- [ ] Carry workspace through jobs, operations, outbox/inbox, idempotency and audit.
- [ ] Add cross-workspace service/repository/API/worker/export/blob negative tests.
- [ ] Add PostgreSQL RLS policies and transaction-local context for enterprise profile;
      restrict bypass roles.

### Gate 2

- Existing installation upgrades to one default workspace without data loss.
- No tenant-owned record remains unscoped in workspace-aware mode.
- Cross-workspace access tests accept zero leaks.
- Backup/restore and old audit/hash interpretation survive migration.
- Application still operates in one-workspace community mode.

## Phase 3 — Runtime correctness and asynchronous operations

**Goal:** make the existing workflow operationally true before adding research/agent
complexity.

### Durable operation API

- [x] Add `operation` resources and stable operation/error codes.
- [ ] Version API and job payloads; publish OpenAPI compatibility rules.
- [ ] Add idempotency-key semantics, optimistic concurrency, cursor pagination and
      bounded server-side filtering/exports.
- [ ] Replace fixed actor with principal/workspace attribution.

### Job runner

- [x] Add lease renewal and expired-lease reclaim.
- [x] Add graceful shutdown: stop claims, settle/expire leases, readiness false.
- [x] Add worker heartbeat (liveness/readiness rows).
- [ ] Add queue allowlists/concurrency and per-workspace fairness.
- [ ] Harden permanent/transient/unknown error classification and DLQ replay.
- [ ] Add payload schema compatibility and startup migration preflight.

### Scheduler/inbound

- [x] Durable recurring-job table/identity, leader lease and automatic bootstrap/repair.
- [ ] Bootstrap inbound poll, scheduler, sync and retention beats safely (beats seed
      paused; operator activation, alert exposure and production rehearsal remain).
- [x] Restore/laptop sleep/catch-up policy never creates bursts (interval
      fast-forward in `materialize_due_jobs`, covered by tests).
- [ ] Expose last tick/poll, cursor age, missed-tick and stale-heartbeat alerts
      (heartbeat/tick data is persisted; the alert surface remains).

### Campaign/preparation

- [x] Recruiter selection/filter and immutable batches: batch model + explicit-selection
      validation exist (`campaign_service.create_batch`); selection UI/filters remain.
- [ ] Move validation/drafting preparation out of HTTP request into bounded jobs.
- [ ] Return progress/cancel/retry from operation resource.
- [ ] Add manual recruiter and paste-grid intake through the shared importer.

### Attachment and provider truth

- [ ] Extend provider capability contract and fake/Gmail contract tests.
- [ ] Implement upload, magic/type/size, scan/quarantine, approved resume version,
      encrypted blob read, MIME attachment and pre-send hash replay.
- [ ] Block attachment UI/policy when adapter lacks capability.
- [ ] Reconcile provider unknown outcomes through explicit jobs/state, not blind retry.

### Gate 3

- 5,000-row preparation returns promptly and completes via bounded restartable jobs.
- Explicit selected count equals immutable batch membership.
- Restart recovers leases, recurring work and progress without duplicate effects.
- Real allowlisted inbox receives the exact reviewed PDF/link.
- Reply-before-follow-up and provider-crash boundaries pass failure tests.

## Phase 4 — Enterprise-grounded research and message compiler

**Goal:** make unsupported factual assertions structurally non-sendable.

### Domain/schema

- [ ] Split recruiter title from target role and migrate/backfill semantics.
- [ ] Add company source, research snapshot/run/fact and source-policy entities.
- [ ] Add recipient envelope, evidence atom, message plan, sentence ledger and explicit
      draft revision schema.
- [ ] Add voice profile, model registry, policy bundle and agent evaluation records.

### Research boundary

- [ ] Company resolver with ambiguity/quarantine.
- [ ] Restricted fetcher process/adapter with HTTPS, DNS/IP/redirect SSRF defenses,
      host/content/size/time/rate/robots/terms policy and no script execution.
- [ ] Immutable sanitized snapshots and company/target-role cache.
- [ ] Typed extraction proposals with quote/source/freshness and activation review.
- [ ] Research source quarantine and evidence revocation.

### Grounded compiler

- [ ] One immutable recipient envelope per job; no multi-contact strict prompt.
- [ ] ID-only content plan with evidence scope/freshness checks.
- [ ] Typed sentence ledger and deterministic factual rendering.
- [ ] Entity/number/date/title/employer/company/role cross-checks.
- [ ] Creative mode review-only; strict mode only send-enabled.
- [ ] Human edits adding facts enter `NEEDS_EVIDENCE`.
- [ ] Approval binds/replays envelope, ledger, evidence, resume, policy/compiler/model/
      prompt/template/voice versions.
- [ ] Advisory LLM QA cannot override deterministic rejection.

### Model governance and quality

- [ ] Approved model/use-case/data-policy registry and transactional budget reservation.
- [ ] Version prompt/schema/compiler/policy/model/voice/evaluation bundle.
- [ ] Owner voice profile and approved rhetorical patterns.
- [ ] Style/repetition/cliché/edit-distance metrics without AI detector gate.
- [ ] Deterministic fallback and model/provider/source kill switches.

### Evaluation/red team

- [ ] Golden, property-based and mutation corpus from AGENT_SAFETY.md.
- [ ] Cross-contact/company/workspace, valid-id unsupported claim, stale evidence,
      prompt injection, Unicode, number/date and edit attacks.
- [ ] Zero accepted unsupported propositions/cross-envelope facts in strict release
      corpus.
- [ ] Live canary only to allowlisted test inboxes.

### Gate 4

- Every factual sentence in a send-eligible draft has compatible active evidence.
- Removing/changing evidence or envelope invalidates approval.
- Company-specific language is reconstructable from source quote/snapshot.
- Creative/free-text output cannot enter send queue.
- Reviewer can explain every specific phrase.
- Safety evaluation and integration suites run with no unexpected skip.

## Phase 5 — Review workspace, replies and complete follow-ups

**Goal:** ship the human operating experience around the safe core.

### Recruiter Directory

- [ ] Canonical Recruiters page with manual, paste, file and Sheets intake.
- [ ] Filters/saved views by company/title/target role/source/validation/research/draft/
      send/reply/follow-up.
- [ ] Explicit per-row and selected-row operations with count/cost/duration preview.

### Research/draft review

- [ ] Company/role resolution review and source controls.
- [ ] Draft workspace shows envelope, evidence quotes/freshness, sentence ledger,
      claims, style/similarity, resume, policy, versions and timeline.
- [ ] Save new revision, regenerate, reject, pause, do-not-contact, approve & queue.
- [ ] Changed fields/evidence produce stale status and safe recovery path.

### Replies/follow-ups

- [ ] Store minimum encrypted review excerpt with configured retention.
- [ ] Reply/OOO/unsubscribe/bounce/ambiguous queues and operator actions.
- [ ] Implement stage-general `followup_1` and `followup_2`, or expose only one.
- [ ] Follow-up draft approval according to O8; no automatic human reply.
- [ ] Conversation/thread and cancellation audit timeline.

### Primary UI

- [ ] Next.js is canonical; frontend auth/session/CSRF/CSP/accessibility tests.
- [ ] Declare Jinja/HTMX parity subset or deprecation plan (O15).
- [ ] Async operation status survives reload and supports stable retry/cancel.

### Gate 5

- A new recruiter can be manually added, validated, researched, drafted, edited,
  approved, queued, sent and reply-cancelled through the UI with one audit chain.
- Wrong/stale evidence blocks approval visibly.
- Advertised follow-up count equals implemented/tested stages.
- Bulk operations cannot include unselected contacts or bypass review policy.

## Phase 6 — Enterprise identity, secrets and privacy

**Goal:** support serious team-based self-hosting.

### Identity/authorization

- [ ] OIDC Authorization Code + PKCE, secure sessions, CSRF and revocation.
- [ ] Capability RBAC at command/query boundaries.
- [ ] Scoped/hashed/expiring service credentials and rotation.
- [ ] Local bootstrap/break-glass recovery and audit.
- [ ] Sensitive-action step-up/dual-control policy hooks.

### Secrets/cryptography

- [ ] SecretsProvider contracts: OS keychain, mounted file, Vault/KMS-compatible.
- [ ] Versioned per-workspace DEKs and separate encryption/HMAC/session/OAuth/backup
      keys.
- [ ] Dual-read/new-write online rotation and backfill verification.
- [ ] Secret/PII leakage regression across logs/traces/errors/support bundles.

### Privacy/lifecycle

- [ ] Workspace-configurable retention by data class.
- [ ] Export/correction/deletion operations and suppression exceptions.
- [ ] Blob/database orphan and integrity reconciliation.
- [ ] Workspace deletion and backup deletion-replay process.
- [ ] Provider/model/source data processing and region visible to operator.

### Gate 6

- OIDC, service-account, RBAC and cross-workspace tests pass.
- Key rotation and restore pass without data loss or secret disclosure.
- Privacy lifecycle operations are authorized, audited and resumable.
- Local token/keyring mode is clearly limited to community profile.

## Phase 7 — Production deployment, observability and recovery

**Goal:** produce a supportable self-hosted release.

### Deployment

- [ ] Reference containers for web/worker/scheduler/migration with non-root user,
      health probes, graceful termination, explicit resources and pinned base images.
- [ ] Secure Compose/reference profile: generated secrets, localhost-only DB exposure,
      TLS proxy guidance, volumes, backups and process ordering.
- [ ] External PostgreSQL/object storage/secrets/OTel adapter configuration.
- [ ] Migration preflight, expand/contract and rolling-compatibility policy.

### Telemetry/SLO

- [ ] OpenTelemetry traces, metrics and redacted structured logs.
- [ ] Dashboards/alerts for request, queue, heartbeat, inbound, send gate, provider,
      research, model, grounding, backup and migration health.
- [ ] Stable telemetry schema/cardinality/redaction tests.
- [ ] Reference SLOs and burn/freshness/reconciliation alerts.
- [ ] Actionable runbooks from OPERATIONS.md/THREAT_MODEL.md.

### Backup/DR

- [ ] Consistent database + encrypted blob backup with separate key custody.
- [ ] Optional off-host/immutable target; integrity and retention.
- [ ] Automated restore to isolated environment and application/schema/object checks.
- [ ] Post-restore global halt, provider/cursor/job/blob reconciliation and operator
      confirmation.
- [ ] Meet and record configured RPO/RTO.

### Gate 7

- Fresh production profile deploys with no static/default production credentials.
- Restart/upgrade/rollback-or-forward-fix and restore drills pass.
- Configured SLIs are measured and alerts/runbooks exercised.
- Support bundle excludes sensitive content by default.
- No HA claim unless multi-replica/DB/failover gates are separately implemented.

## Phase 8 — Open-source stable release

**Goal:** publish a credible, maintainable self-hosted project.

- [ ] O9 license, third-party notices and dependency-license policy complete.
- [ ] SECURITY supported versions/disclosure channel and response process active.
- [ ] CONTRIBUTING, governance, code of conduct, support boundaries and architecture
      review process published.
- [ ] Provider/plugin contribution and contract-test policy.
- [ ] Versioned install/upgrade/backup/restore/admin/user documentation.
- [ ] Release build produces packages/images, checksums, SBOM and signed provenance.
- [ ] Release notes include status matrix, migrations, threat delta, evaluation report,
      limitations and test skips.
- [ ] Clean external installation and upgrade rehearsal by someone other than author.

### Gate 8

- Project is legally open source, reproducibly installable, securely reportable,
  support-bounded and upgradeable.
- README contains no target capability phrased as shipped.
- Stable tag/artifacts correspond to tested documentation and schema.

## Phase 9 — Enterprise self-hosted preview

**Goal:** validate team/enterprise adapters without hosted SaaS.

- [ ] Test supported OIDC providers and group/role mappings.
- [ ] Audit export/integration, external KMS/Vault, object storage, PostgreSQL and OTel.
- [ ] Multi-workspace scale/fairness/isolation and operator UX.
- [ ] Configurable egress, retention, region and policy bundles.
- [ ] Upgrade/support matrix and enterprise runbooks.
- [ ] Independent security review/penetration test and threat closure.

### Gate 9

- Enterprise deployment profile and compatibility matrix are evidence-backed.
- Cross-workspace and least-privilege tests pass under load/failure.
- “Enterprise-ready” remains unclaimed until this gate and support commitments pass.

## Phase 10 — Hosted SaaS decision (`DEFERRED`)

Requires a new approved plan covering:

- independent SaaS threat/privacy/legal review;
- tenant isolation under load and noisy-neighbor control;
- billing, quotas, abuse/spam operations and customer support;
- regional infrastructure/data residency and incident notification;
- HA, SRE staffing, availability/error budgets and provider contracts;
- secure provisioning/deprovisioning and possibly SCIM;
- public endpoint/webhook and DDoS strategy;
- platform-level abuse suppression separated from tenant data.

No implementation or marketing begins from this document alone.

## 4. Definition of done for every implementation PR

- requirement/ADR and status identified;
- server-side authorization and workspace scope;
- state transitions/invariants and idempotency defined;
- migration/backfill/compatibility where data changes;
- unit + DB integration + failure + security/agent regression as applicable;
- telemetry with stable error codes and PII redaction;
- operator/user failure and retry path;
- docs/status/OpenAPI updated;
- no new real-provider path enabled in dev/staging;
- reviewer evidence attached.

## 5. First code tranche after owner approval

Do not implement the most visible UI first. Recommended first tranche:

1. [ ] release/CI truth and mandatory integration profiles;
2. [x] organization/workspace/principal schema plus scoped context
       (migration `c3d4e5f6a7b8`; enforcement gate remains);
3. [x] job lease reclaim/renewal, heartbeat and recurring bootstrap;
4. [x] explicit campaign batches and asynchronous operation resource;
5. [ ] attachment contract truthfulness;
6. [ ] recipient-envelope and evidence schema;
7. [ ] strict compiler increment with adversarial fixtures;
8. [ ] Recruiter Directory/review UI on top of those safe commands.

This order prevents the UI and new research tables from deepening current single-user,
synchronous and free-text assumptions.

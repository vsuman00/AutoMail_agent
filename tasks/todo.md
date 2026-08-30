# AutoMail Gap-Closure Task List

This checklist implements `tasks/plan.md`. Check a task only when its acceptance
criteria, verification steps and the standing Definition of Done are satisfied.

## Standing Definition of Done

- [ ] Acceptance criteria and error paths are covered by tests that fail without the change.
- [ ] Focused runtime behavior is verified, not only linted or typechecked.
- [ ] Existing backend and relevant frontend checks pass.
- [ ] Migrations, compatibility, security, observability and rollback are addressed where relevant.
- [ ] Documentation describes the resulting current state.
- [ ] Human review approves the task or checkpoint before merge/deploy.

## Phase S: Stabilize Current Evidence

### S01: Classify and resolve current placeholders

**Status:** Implementation present; closure open for human review. Empty enterprise WIP
files were removed, and the SBOM/license generator now produces deterministic outputs.

**Description:** Inventory each untracked/staged artifact, preserve intentional owner
work, and ensure active repository files are either substantive implementation or
absent. Generated evidence must be reproducible from a reviewed script.

**Acceptance criteria:**

- [ ] Every zero-byte source/migration/test/configuration file has an explicit owner and disposition.
- [ ] No active import, migration discovery, Compose selection or release job depends on an empty file.
- [ ] SBOM/license outputs are reproducible and version metadata matches `pyproject.toml`.

**Verification:**

- [ ] Zero-byte scan excludes only documented tool/vendor sentinel files.
- [ ] `git diff --check` passes and no user-owned change is lost.

**Dependencies:** None

**Files likely touched:** working-tree artifacts listed by `git status`,
`scripts/generate_sbom.py`, generated evidence files

**Estimated scope:** Small

### S02: Restore migration graph integrity

**Status:** Implementation present; closure open for human review. The empty revision
was removed, the duplicate request-hash migration was made idempotent, and the graph
now has one discoverable head.

**Description:** Restore migration discoverability without prematurely applying the
T21/T22 NOT NULL or RLS contract. Keep expand/backfill and enforcement phases separate.

**Acceptance criteria:**

- [ ] `alembic heads` and `alembic history --verbose` succeed with exactly the intended head.
- [ ] Clean install and upgrade/downgrade/upgrade use `AUTOMAIL_TEST_DATABASE_URL`.
- [ ] The enforcement migration is implemented only after T18-T20 prove path scoping.

**Verification:**

- [ ] `tests/db/test_migration.py` runs rather than skips.
- [ ] Prior committed migration fixtures preserve data and deterministic default-workspace backfill.

**Dependencies:** S01

**Files likely touched:** `alembic/versions/`, `tests/db/test_migration.py`,
`.github/workflows/ci.yml`, `docs/MIGRATIONS.md`

**Estimated scope:** Small

### S03: Make worker time deterministic

**Status:** Implementation present; closure open for human review. Worker handlers now
read the runner-injected clock; the CI-equivalent full suite passes.

**Description:** Carry the application/worker clock through send execution and remove
wall-clock dependence from deterministic tests.

**Acceptance criteria:**

- [ ] Worker handlers use the injected clock for approval, policy and retry decisions.
- [ ] Campaign-flow and DLQ replay tests pass on dates beyond their fixture timestamp.
- [ ] A regression test fails if a handler reintroduces a direct wall-clock dependency.

**Verification:**

- [ ] The two currently failing integration tests pass.
- [ ] Full backend suite passes twice with different frozen dates.

**Dependencies:** None

**Files likely touched:** `app/workers/handlers.py`, worker construction/registry code,
`tests/integration/test_flow.py`, `tests/integration/test_phase3_ui.py`

**Estimated scope:** Small

### S04: Restore a non-live recovery drill

**Status:** Implementation present; runtime archive evidence remains open. The drill
restores to a named scratch database and refuses a configured drill target; a real
encrypted archive drill still must be run and retained.

**Description:** Restore the accepted scratch-database drill, then extend it only with
non-destructive integrity and reconciliation evidence.

**Acceptance criteria:**

- [ ] Drill decrypts one archive and restores only into a uniquely named scratch database.
- [ ] Configured production/development database cannot be mutated by the drill.
- [ ] Sending is halted after restore, resume is refused before reconciliation, and operator confirmation is required.

**Verification:**

- [ ] Failure-injection tests cover missing archive, bad key, corrupt dump and reconciliation failure.
- [ ] Drill records schema/version, row/blob/hash checks, RPO/RTO and final cleanup.

**Dependencies:** S01

**Files likely touched:** `scripts/restore_drill.py`, `app/services/recovery_service.py`,
`tests/unit/test_backup.py`, recovery integration tests, `docs/OPERATIONS.md`

**Estimated scope:** Medium

### S05: Restore mandatory CI evidence

**Status:** Implementation present; remote execution evidence remains open. The
workflow now defines backend, migration, frontend, security and SBOM jobs with
unexpected-skip rejection.

**Description:** Reinstate separate backend, migration, frontend and security evidence
jobs with deterministic dependencies and explicit unexpected-skip rejection.

**Acceptance criteria:**

- [ ] Backend unit/integration/failure/security/prompt profiles run with retained summaries.
- [ ] Migration replay uses `AUTOMAIL_DATABASE_URL` and `AUTOMAIL_TEST_DATABASE_URL` correctly.
- [ ] Frontend install-from-lock, lint, typecheck/test where available, and production build are mandatory.

**Verification:**

- [ ] Deliberate migration skip, frontend lint failure and backend failure each fail CI.
- [ ] SBOM generation either produces validated artifacts or is not advertised as a passing gate.

**Dependencies:** S01, S02

**Files likely touched:** `.github/workflows/ci.yml`, `pyproject.toml`,
`web/package.json`, `tests/db/test_migration.py`, release-status documentation

**Estimated scope:** Medium

### S06: Implement truthful PDF quarantine and scanning

**Status:** Partial implementation; scanner-provider decision and restore evidence
remain open. Uploads are pending until an attestation is recorded, and clean,
infected, scanner-error and scanner-unavailable outcomes are persisted explicitly.

**Description:** Separate format validation from malware scanning. New uploads remain
quarantined until an approved scanner adapter records a verifiable clean result.

**Acceptance criteria:**

- [ ] New uploads cannot become reviewable from extension, MIME and magic checks alone.
- [ ] Clean, infected, scanner-error and scanner-unavailable outcomes are explicit and fail closed.
- [ ] Approval/send replays the clean scan result, blob hash and scanner policy version.

**Verification:**

- [ ] Fake-scanner contract tests cover every outcome without real PII.
- [ ] Backup/restore preserves encrypted bytes, scan evidence and approval binding.

**Dependencies:** T11; owner approves local scanner/provider policy

**Files likely touched:** `app/services/resume_service.py`, resume models/migration,
scanner adapter, `tests/unit/` and attachment integration tests

**Estimated scope:** Medium

### S07: Restore Compose and container truth

**Status:** Implementation present; startup/health evidence remains open. The default
Compose file now defines database, migration, web, worker and scheduler roles, and the
reference image builds as non-root.

**Description:** Keep one unambiguous development Compose entry point and build a
reference image that can run explicit web, worker, scheduler and migration commands.

**Acceptance criteria:**

- [ ] Default `docker compose config` succeeds and `make db-up` selects the intended file.
- [ ] Image builds from a clean checkout as a non-root user.
- [ ] Web, worker, scheduler and migration roles have distinct commands and health behavior.

**Verification:**

- [ ] Clean image build and Compose startup/health smoke tests pass.
- [ ] No production or HA claim is made from the development Compose profile.

**Dependencies:** S01

**Files likely touched:** `Dockerfile`, Compose files, `Makefile`, container smoke tests,
`docs/OPERATIONS.md`

**Estimated scope:** Medium

### S08: Reconcile status and evidence

**Status:** Implementation present; final contradiction review and human checkpoint
remain open. README, readiness and gap-report status now reflect the stabilized code
and retain unvalidated enterprise claims as targets.

**Description:** Update status documents only from current code and retained evidence,
using `IMPLEMENTED`, `PARTIAL`, `TARGET`, `DEFERRED`, `BLOCKED` and `UNVALIDATED`
consistently.

**Acceptance criteria:**

- [ ] Manual intake and selected-batch UI are described as implemented slices with browser evidence pending.
- [ ] T09, T12, T14, T16 and T17 statuses match their actual closure state.
- [ ] Every release claim links to current test, migration, browser, provider or restore evidence.

**Verification:**

- [ ] Documentation contradiction review passes across README, readiness, plans and ADR status.
- [ ] No target or placeholder is presented as shipped implementation.

**Dependencies:** S01-S07

**Files likely touched:** `README.md`, `docs/ENTERPRISE_READINESS.md`,
`tasks/plan.md`, `tasks/todo.md`, relevant ADR/status references

**Estimated scope:** Small

## Checkpoint S: Trustworthy Baseline

- [ ] S01-S08 satisfy the standing Definition of Done.
- [ ] Backend, frontend, migration and restore evidence is green and retained.
- [ ] No live provider or configured database was touched by automated verification.
- [ ] Owner approves continuation into feature and enterprise phases.

## Phase A: Personal Send Safety

### T01: Enforce the sending kill switch at execution time

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint A approval.

**Description:** Make `sending_enabled` a hard invariant at the worker and
transactional send boundary, including initial and follow-up sends.

**Acceptance criteria:**

- [ ] Disabled sending cannot call fake or Gmail provider submit methods.
- [ ] Initial and follow-up jobs fail with one stable, non-retryable error code.
- [ ] Enabling sending preserves staging allowlist and existing gate behavior.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_gate.py tests/integration/test_settings_integration.py`
- [ ] Full checks: `make lint && make typecheck && make test`

**Dependencies:** None

**Files likely touched:** `app/workers/handlers.py`, `app/services/send_orchestrator.py`,
`app/domain/error_codes.py`, `tests/integration/test_gate.py`

**Estimated scope:** Medium

### T02: Make the sealed campaign batch authoritative

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint A approval.

**Description:** Require a sealed batch for campaign preparation, outreach creation and
send-job enqueueing; derive recipients only through batch membership.

**Acceptance criteria:**

- [ ] Selecting one of two campaign contacts creates exactly one outreach/job.
- [ ] Missing, unsealed, foreign-workspace or mismatched-campaign batches are rejected,
      and legacy UI/API paths cannot fall back to all contacts.
- [ ] Batch identity is persisted through outreach, job payload and audit correlation.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_campaign_batches.py tests/integration/test_phase3_ui.py`
- [ ] Runtime check: selected recipient count equals outreach and queued-job counts.

**Dependencies:** None

**Files likely touched:** `app/db/models/campaign.py`, `app/services/campaign_service.py`,
`app/api/routes/api_v1_campaigns.py`, `tests/integration/test_campaign_batches.py`

**Estimated scope:** Medium

### T03: Enforce one immutable approval decision per draft

**Status:** Implementation present; closure open pending current migration replay,
standing Definition of Done and Checkpoint A approval.

**Description:** Replace check-then-insert approval behavior with a database-backed,
race-safe invariant and explicit immutable draft-revision semantics.

**Acceptance criteria:**

- [ ] Concurrent decisions cannot create multiple approvals for one draft revision.
- [ ] Repeated identical decisions are idempotent; conflicting decisions return a stable conflict.
- [ ] Send lookup cannot encounter multiple approval rows.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_races.py tests/integration/test_gate.py`
- [ ] Migration replay proves the uniqueness constraint.

**Dependencies:** None

**Files likely touched:** `app/db/models/messaging.py`, `app/services/approval_service.py`,
`alembic/versions/`, `tests/integration/test_races.py`

**Estimated scope:** Medium

### T04: Make OAuth transport environment-safe

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint A approval.

**Description:** Restrict insecure OAuth transport to local development and issue secure
OAuth state cookies in TLS environments.

**Acceptance criteria:**

- [ ] Staging/prod never set `OAUTHLIB_INSECURE_TRANSPORT`.
- [ ] OAuth state cookies are Secure, HttpOnly and SameSite-protected outside localhost.
- [ ] OAuth errors are redacted and callback return targets remain allowlisted.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_phase6_security.py tests/unit/test_security_tokens.py`
- [ ] Configuration tests cover dev, staging and prod behavior.

**Dependencies:** None

**Files likely touched:** `app/core/oauth.py`, `app/api/routes/ui_settings.py`,
`app/services/integrations.py`, `tests/integration/test_phase6_security.py`

**Estimated scope:** Medium

## Checkpoint A: No Unintended Send

- [ ] T01-T04 satisfy the standing Definition of Done.
- [ ] Disabled-send and one-of-two-recipient demonstrations pass.
- [ ] Security-focused review completed.
- [ ] Owner approves Phase B.

## Phase B: Runtime and Provider Correctness

### T05: Process all Gmail pages before cursor advancement

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint B approval.

**Description:** Add `nextPageToken` iteration, durable deduplication and final cursor
commit semantics to Gmail history and fallback message listing.

**Acceptance criteria:**

- [ ] Multi-page history and more-than-100-message fallback tests process every message.
- [ ] Cursor advances only after every page/message is durably handled.
- [ ] Mid-page failure resumes without loss or duplicate side effects.

**Verification:**

- [ ] Focused provider/inbound contract tests pass with paginated fakes.
- [ ] Reply-before-follow-up integration test passes across a simulated restart.

**Dependencies:** T04

**Files likely touched:** `app/providers/gmail_api.py`, `app/providers/gmail.py`,
`app/services/inbound_service.py`, `tests/integration/test_reconcile.py`

**Estimated scope:** Medium

### T06: Reconcile every uncertain provider outcome

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint B approval.

**Description:** Normalize post-gate exceptions and timeout results into one
provider-outcome-unknown state with one idempotent reconciliation job.

**Acceptance criteria:**

- [ ] Exceptions after the committed gate never cause blind send retry.
- [ ] Exactly one reconciliation job exists for each unknown attempt.
- [ ] Stable Message-ID/provider IDs resolve accepted, rejected and still-unknown outcomes.

**Verification:**

- [ ] Failure-injection tests cover provider exception before response persistence.
- [ ] Existing timeout and replay tests remain green.

**Dependencies:** T01

**Files likely touched:** `app/services/send_orchestrator.py`, `app/workers/handlers.py`,
`app/workers/runner.py`, `tests/integration/test_reconcile.py`

**Estimated scope:** Medium

### T07: Add atomic lease renewal and lost-lease cancellation

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint B approval.

**Description:** Renew leases with an ownership-checked atomic update and integrate a
renewal loop into long-running handlers.

**Acceptance criteria:**

- [ ] Renewal succeeds only for the current owner and unexpired lease.
- [ ] A handler stops external side effects after losing its lease.
- [ ] Long handlers are not reclaimed while valid renewal continues.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_runtime_ops.py tests/integration/test_phase6_recovery.py`
- [ ] Two-worker failure test proves no stale worker can overwrite a reclaimed lease.

**Dependencies:** None

**Files likely touched:** `app/workers/runner.py`, `app/workers/handlers.py`,
`app/db/models/reliability.py`, `tests/integration/test_runtime_ops.py`

**Estimated scope:** Medium

### T08: Complete the durable operation contract

**Status:** Implementation present; closure open pending the current full-suite rerun,
standing Definition of Done and Checkpoint B approval.

**Description:** Make operation creation concurrency-safe and define request hashes,
stable errors, terminal progress behavior and API acceptance semantics.

**Acceptance criteria:**

- [ ] Concurrent identical requests return the same operation without an integrity error.
- [ ] Reusing a key with a different request hash returns a stable conflict.
- [ ] Async creation returns 202; terminal progress is monotonic and bounded; lists use
      cursor pagination and versioned response semantics.

**Verification:**

- [ ] Focused tests: `pytest tests/integration/test_operations.py`
- [ ] OpenAPI/API contract snapshot verifies status and error shape.

**Dependencies:** None

**Files likely touched:** `app/db/models/operations.py`, `app/services/operation_service.py`,
`app/api/routes/api_v1_operations.py`, `tests/integration/test_operations.py`

**Estimated scope:** Medium

### T09: Make mandatory release checks explicit in CI

**Status:** Reopened. A previous implementation claimed separate mandatory jobs, but
the current working-tree CI runs only unit/prompt tests, uses the wrong migration
environment variable and omits frontend, integration and skip-rejection evidence.

**Description:** Add frontend, migration replay, skip enforcement and security/dependency
checks as separate mandatory CI jobs with retained evidence.

**Acceptance criteria:**

- [ ] Backend, frontend and clean migration jobs all run on pull requests.
- [ ] Mandatory suites fail on unexpected skips.
- [ ] Dependency resolution is deterministic and documented; secret/dependency scans
      block high-confidence or high-severity findings.

**Verification:**

- [ ] CI configuration lint passes and a pull request executes every mandatory job.
- [ ] Deliberate skipped migration test and frontend lint failure each fail the profile.

**Dependencies:** T03, T08

**Files likely touched:** `.github/workflows/ci.yml`, `pyproject.toml`,
`web/package.json`, `docs/IMPLEMENTATION_PLAN.md`

**Estimated scope:** Medium

## Checkpoint B: Failure-Recovery Truth

- [ ] T05-T09 satisfy the standing Definition of Done.
- [ ] Pagination, provider crash, worker crash and duplicate request tests pass.
- [ ] CI has zero unexpected skips.
- [ ] Owner approves Phase C.

## Phase C: Complete Personal Workflow

### T10: Require approval for each follow-up draft

**Status:** Implementation present; follow-up drafts are materialized before provider
execution and require a distinct content-hash approval. Gate S/C remains open.

**Description:** Materialize follow-up drafts before scheduling and require a distinct
content-hash approval before each follow-up send.

**Acceptance criteria:**

- [x] No follow-up provider call occurs without an unexpired approval for exact content.
- [x] Reply, bounce, unsubscribe or content change invalidates/cancels the send.
- [x] UI/API expose review state and advertise only implemented, tested follow-up stages.

**Verification:**

- [x] Focused scheduler, race and approval tests pass.
- [x] Integration flow demonstrates initial approval does not authorize follow-up content.

**Dependencies:** T03, T05

**Files likely touched:** `app/services/followup_service.py`, `app/services/send_orchestrator.py`,
`app/api/routes/api_v1.py`, `tests/integration/test_races.py`

**Estimated scope:** Medium

### T11: Publish the PDF attachment capability contract

**Status:** Implementation present; adapters publish explicit fail-closed PDF capability
and campaign approval enforces it. Gate S/C remains open.

**Description:** Define provider capability discovery and block attachment mode unless
the selected adapter supports exact reviewed PDF delivery.

**Acceptance criteria:**

- [x] Fake and Gmail adapters publish explicit attachment capability.
- [x] Unsupported attachment mode fails before approval/send.
- [x] API/UI report capability without implying unavailable support.

**Verification:**

- [x] Provider contract tests cover supported and unsupported adapters.
- [x] API capability response is documented and snapshot-tested.

**Dependencies:** None; owner confirms PDF-only default

**Files likely touched:** `app/providers/base.py`, `app/providers/fake.py`,
`app/providers/gmail.py`, `docs/API.md`

**Estimated scope:** Small

### T12: Store and bind reviewed PDF versions

**Status:** Partial. Validation, encryption and hash binding exist; uploads now remain
pending until an explicit scanner attestation, while scanner-provider and backup/
restore evidence remain pending.

**Description:** Add encrypted PDF blob storage, scan/quarantine state and immutable
version/hash binding from batch to draft approval.

**Acceptance criteria:**

- [ ] Only valid, size-bounded, scanned PDF bytes become reviewable.
- [x] Approval binds blob version, SHA-256 hash and attachment/link mode.
- [x] Changed, missing or quarantined bytes invalidate approval and block send.

**Verification:**

- [x] Upload validation, encryption, tamper and missing-blob tests pass.
- [x] Scanner/quarantine transition tests cover clean, infected, scanner-error and
      scanner-unavailable outcomes.
- [ ] Backup/restore fixture preserves encrypted bytes and metadata integrity.

**Dependencies:** T03, T11

**Files likely touched:** `app/db/models/identity.py`, `app/core/uploads.py`,
`app/services/approval_service.py`, `alembic/versions/`

**Estimated scope:** Medium

### T13: Deliver the exact approved PDF through Gmail

**Status:** Implementation present; live allowlisted-mailbox evidence remains pending.

**Description:** Add MIME attachment transport and pre-send hash replay, then prove exact
delivery to an allowlisted mailbox.

**Acceptance criteria:**

- [x] Gmail MIME contains the exact approved filename, MIME type and bytes.
- [x] Pre-send replay blocks hash/mode/version mismatch.
- [ ] Fake/Gmail contract tests and allowlisted mailbox evidence agree.

**Verification:**

- [x] Unit MIME and provider contract tests pass.
- [ ] Human-approved allowlisted mailbox receives matching SHA-256 bytes.

**Dependencies:** T06, T12

**Files likely touched:** `app/providers/mime.py`, `app/providers/gmail.py`,
`app/services/send_orchestrator.py`, `tests/unit/test_mime.py`

**Estimated scope:** Medium

### T14: Add manual and paste-grid recruiter intake

**Status:** Partial. Manual/paste intake and row-level validation exist; authoritative
workspace scoping and live browser/accessibility evidence remain pending.

**Description:** Route manual and pasted rows through the same validation, provenance,
deduplication, suppression and quarantine pipeline as file imports.

**Acceptance criteria:**

- [x] Manual/paste/file inputs produce equivalent normalized records and provenance.
- [x] Duplicate, invalid and suppressed rows are reported per row.
- [ ] No input path bypasses import limits or workspace scope.

**Verification:**

- [x] Import integration tests cover mixed valid/invalid pasted rows.
- [ ] UI/API manual entry and paste flows pass accessibility/basic interaction checks.

**Dependencies:** T08

**Files likely touched:** `app/services/import_service.py`, `app/api/routes/api_v1.py`,
`web/src/app/`, `tests/integration/test_imports.py`

**Estimated scope:** Medium

### T15: Add selected-recipient operations to the primary UI

**Status:** Implementation present; backend and static frontend evidence pass, while
browser selection/reload evidence and Checkpoint C remain open.

**Description:** Build recipient selection, batch preview and durable preparation
progress around the authoritative batch and operation resources.

**Acceptance criteria:**

- [x] Selection count, batch count, operation count and eventual outreach count match.
- [x] Preparation returns an operation, survives reload and exposes retry/cancel safely.
- [x] No UI or API path can silently expand selection to all contacts.

**Verification:**

- [x] Backend batch/operation integration tests pass.
- [x] Frontend lint/build pass; browser-level selection/reload evidence remains pending.

**Dependencies:** T02, T08, T14

**Files likely touched:** `app/api/routes/api_v1_campaigns.py`,
`app/services/campaign_service.py`, `web/src/app/`, `tests/integration/test_campaign_batches.py`

**Estimated scope:** Medium

## Checkpoint C: Supervised Real-Email Pilot

- [ ] T10-T15 satisfy the standing Definition of Done.
- [ ] Full allowlisted workflow and attachment hash proof pass.
- [ ] Restore drill leaves sending halted pending reconciliation.
- [ ] Owner approves the first real-recipient pilot.

## Phase D: Workspace Isolation and Authorization

### T16: Resolve capabilities from active membership

**Status:** Implementation present; closure open. Capabilities derive from persisted
membership state and focused negative tests pass, but the task remains open until its
acceptance boxes, full-suite evidence and checkpoint are complete.

**Description:** Remove caller-controlled role authority and derive capabilities from
the active membership's persisted role and active principal state.

**Acceptance criteria:**

- [x] Forged `WorkspaceContext.role_slug` cannot elevate permissions.
- [x] Disabled principal/membership returns no capabilities.
- [x] Capability changes take effect from database state without context forgery.

**Verification:**

- [x] Focused tests: `pytest tests/integration/test_tenancy.py`
- [x] Negative tests cover auditor-to-owner escalation attempts.

**Dependencies:** None

**Files likely touched:** `app/services/tenancy.py`, `app/db/models/tenancy.py`,
`tests/integration/test_tenancy.py`

**Estimated scope:** Small

### T17: Introduce authoritative request context dependencies

**Status:** Partial. `ContextDep` and capability dependencies exist and the operations
router has focused context tests. Other protected API/UI routes still use global or
first-row assumptions, so this task is not complete.

**Description:** Resolve principal, organization and workspace once per request and
provide reusable query/command capability dependencies.

**Acceptance criteria:**

- [ ] Every protected API request has an authenticated principal and active workspace.
- [ ] Missing/foreign workspace returns scoped 401/403/404 without existence leaks.
- [ ] Community token maps only to the default owner membership.

**Verification:**

- [ ] API dependency tests cover valid, absent, inactive and foreign contexts.
- [ ] Existing community API behavior remains compatible.

**Dependencies:** T16

**Files likely touched:** `app/main.py`, `app/api/dependencies.py`,
`app/core/security.py`, `tests/integration/test_tenancy.py`

**Estimated scope:** Medium

### T18: Scope campaign, drafting, approval and send paths

**Description:** Carry workspace context through the complete campaign-to-send vertical
slice and reject cross-workspace references.

**Acceptance criteria:**

- [ ] Campaign, batch, outreach, draft, approval and attempt queries require one workspace.
- [ ] Jobs cannot reference outreach from another workspace.
- [ ] Audit entries have authoritative workspace attribution and campaign/outreach lists
      use bounded cursor pagination.

**Verification:**

- [ ] Cross-workspace campaign/send negative tests pass.
- [ ] Community single-workspace end-to-end test remains green.

**Dependencies:** T17, T02, T03

**Files likely touched:** `app/services/campaign_service.py`, `app/services/drafting_service.py`,
`app/services/send_orchestrator.py`, `tests/integration/test_tenancy.py`

**Estimated scope:** Medium

### T19: Scope contacts, imports, Sheets and integrations

**Description:** Apply workspace ownership to contact intake, synchronization,
credentials and provider connections without global first-row lookups.

**Acceptance criteria:**

- [ ] Contact/import/sync/provider queries cannot cross workspace boundaries.
- [ ] Import/sync idempotency and provider credential resolution are workspace-scoped.
- [ ] Raw import PII follows explicit encryption/retention rules and list endpoints use
      bounded cursor pagination.

**Verification:**

- [ ] Cross-workspace import/sync/integration tests pass.
- [ ] Existing file and Sheets workflows remain functional in community mode.

**Dependencies:** T17, T14

**Files likely touched:** `app/services/import_service.py`, `app/sync/engine.py`,
`app/services/integrations.py`, `tests/integration/test_tenancy.py`

**Estimated scope:** Medium

### T20: Scope runtime, operations, audit and observability

**Description:** Carry workspace through jobs, recurring schedules, operations,
outbox/inbox, audit records and operational metrics.

**Acceptance criteria:**

- [ ] Job and recurring execution resolve one workspace before handler work.
- [ ] Operation/audit/metric surfaces reveal no foreign data; runtime idempotency and
      recurring identities include workspace scope.
- [ ] Job payloads are versioned and rejected safely when incompatible.

**Verification:**

- [ ] Cross-workspace worker/operation/audit negative tests pass.
- [ ] Recurring and recovery tests pass for two workspaces.

**Dependencies:** T17, T07, T08

**Files likely touched:** `app/workers/runner.py`, `app/workers/recurring.py`,
`app/services/operation_service.py`, `app/observability/metrics.py`

**Estimated scope:** Medium

### T21: Enforce non-null ownership and scoped constraints

**Description:** After path-level scoping is proven, verify backfill completeness and
contract nullable ownership into database-enforced scope.

**Acceptance criteria:**

- [ ] Every tenant-owned row has non-null workspace ownership.
- [ ] Uniqueness and reference constraints include workspace where required.
- [ ] Upgrade preflight fails safely with an actionable orphan report.

**Verification:**

- [ ] Prior-version fixture upgrades without data loss.
- [ ] Upgrade/downgrade/upgrade and orphan-injection tests pass.

**Dependencies:** T18, T19, T20

**Files likely touched:** `alembic/versions/`, `app/db/models/`,
`tests/db/test_migration.py`, `docs/MIGRATIONS.md`

**Estimated scope:** Medium

### T22: Add enterprise-profile PostgreSQL RLS

**Description:** Add defense-in-depth RLS policies and transaction-local workspace
context for tenant-owned tables while preserving community operation.

**Acceptance criteria:**

- [ ] Direct SQL under workspace A cannot read or mutate workspace B.
- [ ] Missing transaction workspace context fails closed in enterprise profile.
- [ ] Migration/admin roles have explicit, audited bypass semantics.

**Verification:**

- [ ] RLS integration suite covers read, insert, update, delete and worker transactions.
- [ ] Community profile remains functional with documented policy.

**Dependencies:** T21

**Files likely touched:** `alembic/versions/`, `app/db/session.py`,
`tests/integration/test_tenancy.py`, `docs/THREAT_MODEL.md`

**Estimated scope:** Medium

## Checkpoint D: Workspace Isolation

- [ ] T16-T22 satisfy the standing Definition of Done.
- [ ] Cross-workspace suite demonstrates zero leaks.
- [ ] Migration and rollback evidence is retained.
- [ ] Owner approves Phase E.

## Phase E: Strict Grounded Message Compiler

### T23: Add evidence and envelope data foundations

**Description:** Introduce source snapshots, evidence atoms, recipient envelopes,
content plans and sentence-ledger records with immutable versions.

**Acceptance criteria:**

- [ ] Every evidence atom has source, scope, freshness and active/revoked state.
- [ ] Every envelope is bound to one contact, company, target role and workspace.
- [ ] Schema prevents cross-envelope evidence references.

**Verification:**

- [ ] Clean migration and data-model invariant tests pass.
- [ ] Documentation maps every new record to ownership and retention.

**Dependencies:** T21

**Files likely touched:** `app/db/models/evidence.py`, `app/db/models/messaging.py`,
`alembic/versions/`, `tests/db/test_migration.py`

**Estimated scope:** Medium

### T24: Add restricted research and immutable snapshots

**Description:** Resolve companies and fetch allowlisted public sources through an
SSRF-resistant boundary, then store sanitized immutable snapshots and proposed facts.

**Acceptance criteria:**

- [ ] Fetcher blocks private/reserved IPs, unsafe redirects and non-HTTPS sources.
- [ ] Facts retain quote, source, timestamp, scope and review state.
- [ ] Ambiguous companies and unsafe sources enter quarantine, not generation.

**Verification:**

- [ ] SSRF, redirect, size, content-type and DNS-rebinding tests pass.
- [ ] Snapshot immutability and evidence revocation tests pass.

**Dependencies:** T23

**Files likely touched:** `app/services/research_service.py`, `app/providers/research.py`,
`app/db/models/evidence.py`, `tests/integration/test_research.py`

**Estimated scope:** Medium

### T25: Build immutable recipient envelopes and ID-only plans

**Description:** Construct one recipient envelope per drafting job and allow plans to
reference only active, compatible evidence IDs.

**Acceptance criteria:**

- [ ] Drafting jobs never contain multiple contacts or companies.
- [ ] Invalid, stale, revoked or foreign-scope evidence IDs are rejected.
- [ ] Envelope and plan hashes are stable and auditable.

**Verification:**

- [ ] Cross-contact/company/workspace and stale-evidence tests pass.
- [ ] Deterministic replay produces identical hashes.

**Dependencies:** T23

**Files likely touched:** `app/services/drafting_service.py`, `app/domain/grounding.py`,
`app/db/models/evidence.py`, `tests/prompt_regression/test_harness.py`

**Estimated scope:** Medium

### T26: Compile sentences and replay evidence at send

**Description:** Render strict factual sentences deterministically from typed evidence
and bind envelope, ledger, evidence, model/policy and attachment versions to approval.

**Acceptance criteria:**

- [ ] Unsupported propositions and human-added facts enter `NEEDS_EVIDENCE`.
- [ ] Approval becomes stale when any bound version/hash changes.
- [ ] Send gate replays the complete approved evidence/attachment/policy envelope.

**Verification:**

- [ ] Grounded compiler unit/property tests pass.
- [ ] Tamper tests fail closed at approval and send.

**Dependencies:** T13, T25

**Files likely touched:** `app/domain/grounding.py`, `app/services/drafting_service.py`,
`app/services/approval_service.py`, `app/services/send_orchestrator.py`

**Estimated scope:** Medium

### T27: Add adversarial grounding release gates

**Description:** Build golden, mutation and red-team corpora for unsupported,
cross-record, stale and adversarial evidence behavior.

**Acceptance criteria:**

- [ ] Strict corpus accepts zero unsupported or cross-envelope propositions.
- [ ] Removing/changing evidence invalidates every dependent approval.
- [ ] Advisory LLM QA cannot override deterministic rejection.

**Verification:**

- [ ] Prompt regression, property-based and mutation profiles run in CI.
- [ ] Release retains a versioned evaluation report and corpus hash.

**Dependencies:** T24, T26

**Files likely touched:** `tests/prompt_regression/`, `tests/security/`,
`.github/workflows/ci.yml`, `docs/AGENT_SAFETY.md`

**Estimated scope:** Medium

## Checkpoint E: Grounding Claim

- [ ] T23-T27 satisfy the standing Definition of Done.
- [ ] Adversarial release profile meets the bounded strict-mode claim.
- [ ] Evaluation artifacts are retained.
- [ ] Owner approves Phase F.

## Phase F: Production and Enterprise Self-Hosted

### T28: Add OIDC sessions and scoped service credentials

**Description:** Implement Authorization Code with PKCE, secure server sessions,
revocation and hashed/scoped service credentials using capability RBAC.

**Acceptance criteria:**

- [ ] Human login, logout, expiry, revocation and CSRF protections pass.
- [ ] Service credentials are hashed, expiring, scoped and rotatable.
- [ ] Break-glass bootstrap is explicit, audited and disabled after recovery.

**Verification:**

- [ ] OIDC mock-provider, session fixation and least-privilege tests pass.
- [ ] Security review verifies no local token is accepted in enterprise mode.

**Dependencies:** T17, T22

**Files likely touched:** `app/core/security.py`, `app/services/tenancy.py`,
`app/api/routes/auth.py`, `tests/integration/test_auth.py`

**Estimated scope:** Medium

### T29: Add secrets providers and per-workspace key rotation

**Description:** Abstract secret custody and introduce versioned workspace data keys with
dual-read/new-write rotation and verified backfill.

**Acceptance criteria:**

- [ ] Keychain, mounted-file and KMS/Vault-compatible providers share one contract.
- [ ] Encryption, HMAC, session, OAuth and backup keys are domain-separated.
- [ ] Rotation resumes safely and proves every targeted ciphertext migrated.

**Verification:**

- [ ] Provider contract, partial-rotation, rollback and leakage tests pass.
- [ ] Old keys cannot decrypt newly rotated data after retirement.

**Dependencies:** T21

**Files likely touched:** `app/core/crypto.py`, `app/core/secrets.py`,
`app/services/key_rotation.py`, `tests/integration/test_key_rotation.py`

**Estimated scope:** Medium

### T30: Add PII-safe operational telemetry

**Description:** Instrument API, queues, send gates, providers, inbound freshness and
operations with stable OpenTelemetry-compatible traces, metrics and logs.

**Acceptance criteria:**

- [ ] Critical paths expose latency, error, queue-age, cursor-age and unknown-outcome signals.
- [ ] Telemetry contains no raw email, message body, token or secret.
- [ ] Audit remains distinct from mutable operational telemetry.

**Verification:**

- [ ] Telemetry schema/cardinality and redaction snapshot tests pass.
- [ ] Alert exercises fire for stale workers, stale inbox cursor and unknown outcomes.

**Dependencies:** T06, T07, T20

**Files likely touched:** `app/observability/`, `app/main.py`,
`app/workers/runner.py`, `tests/integration/test_phase6_observability.py`

**Estimated scope:** Medium

### T31: Add reference deployment and restore reconciliation

**Description:** Provide non-root web/worker/scheduler/migration containers and automate
consistent backup/restore with a post-restore send halt.

**Acceptance criteria:**

- [ ] Reference deployment separates roles and exposes only required ports.
- [ ] Restore verifies schema, rows, encrypted blobs and keys in isolation.
- [ ] Restored installation remains halted until jobs/provider/cursors/blobs reconcile.

**Verification:**

- [ ] Container build/startup health tests pass.
- [ ] Automated restore drill records RPO/RTO and reconciliation evidence.

**Dependencies:** T13, T20, T29

**Files likely touched:** `Dockerfile`, `compose.prod.yml`, `scripts/restore_drill.py`,
`docs/OPERATIONS.md`

**Estimated scope:** Medium

### T32: Add the reproducible release chain

**Description:** Define supported versions and produce scanned, versioned artifacts with
SBOM, checksums, provenance, migration evidence and release notes.

**Acceptance criteria:**

- [ ] Dependency/secret/SAST/container/license scans run under documented policy.
- [ ] Release build emits immutable artifacts, SBOM, checksums and provenance.
- [ ] Upgrade/rollback passes from every supported prior minor version.

**Verification:**

- [ ] Release candidate pipeline runs from a clean checkout.
- [ ] Independent clean install and prior-version upgrade rehearsal pass.

**Dependencies:** T09, T21, T31; owner selects license before public OSS release

**Files likely touched:** `.github/workflows/release.yml`, `CHANGELOG.md`,
`docs/MIGRATIONS.md`, `docs/ENTERPRISE_READINESS.md`

**Estimated scope:** Medium

### T33: Add authorized and resumable privacy lifecycle operations

**Description:** Implement workspace-configurable retention plus export, correction,
deletion and workspace-removal operations with suppression and backup exceptions.

**Acceptance criteria:**

- [ ] Retention policy is explicit per data class and preserves required suppression hashes.
- [ ] Export/correction/deletion operations are authorized, audited, resumable and scoped.
- [ ] Workspace deletion reconciles database rows, blobs, credentials and backup expiry.

**Verification:**

- [ ] Privacy lifecycle tests cover partial failure, retry and cross-workspace denial.
- [ ] Restore/deletion replay demonstrates the documented backup exception and expiry.

**Dependencies:** T21, T29, T31

**Files likely touched:** `app/services/retention_service.py`, `app/services/privacy_service.py`,
`app/api/routes/api_v1_operations.py`, `tests/integration/test_phase6_retention.py`

**Estimated scope:** Medium

### T34: Validate enterprise scale and security closure

**Description:** Test supported IdPs, multi-workspace fairness, provider limits,
failure recovery and independent threat closure before enterprise preview.

**Acceptance criteria:**

- [ ] Least privilege and cross-workspace isolation hold under concurrent load/failure.
- [ ] Queue fairness and limits prevent one workspace starving another.
- [ ] Independent security findings are fixed or explicitly risk-accepted.

**Verification:**

- [ ] Load, chaos, IdP compatibility and penetration-test evidence is retained.
- [ ] Every enterprise readiness gate links to current release evidence.

**Dependencies:** T28, T29, T30, T31, T32, T33

**Files likely touched:** `tests/load/`, `tests/security/`,
`docs/ENTERPRISE_READINESS.md`, `docs/THREAT_MODEL.md`

**Estimated scope:** Medium

## Checkpoint F: Enterprise Preview

- [ ] T28-T34 satisfy the standing Definition of Done.
- [ ] All enterprise readiness gates have current evidence.
- [ ] Supported version and deployment matrices are published.
- [ ] Owner approves the enterprise-preview label.

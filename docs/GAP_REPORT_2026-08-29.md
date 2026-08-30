# AutoMail Gap Report

**Audit date:** 2026-08-29

**Scope:** architecture, implementation plans, task lists, migrations, backend,
frontend, workers, providers, tests, CI, deployment, recovery and release evidence.

**Overall status:** `PARTIAL`; not ready for enterprise, open-source or production
recovery claims.

## 1. Executive Result

AutoMail has a substantial community/single-workspace baseline. Core send safety,
campaign batches, durable operations, imports, approval, provider reconciliation,
worker leases, recurring jobs and frontend surfaces are real implementation, not only
architecture prose.

The project is not complete against its enterprise target. At the time of this audit,
the most urgent issue was not the amount of missing enterprise functionality. It was
that the checkout's evidence was untrustworthy:

- migration discovery is broken by an empty revision file;
- two integration tests fail because worker time is not consistently injected;
- the current restore-drill edit no longer performs an isolated restore and mutates the
  configured database;
- the current CI edit omits mandatory suites and uses the wrong migration environment
  variable;
- PDF uploads are marked clean without a scanner result;
- an empty Compose file shadows the working development file;
- several Phase E/F files and tests are zero-byte placeholders.

For that reason, the corrected plan introduces Phase S before further feature work.

## 1a. Stabilization implementation progress

The following Phase-S corrections have since been implemented in this checkout:

- worker handlers receive the runner clock, eliminating the two date-dependent
  failures;
- the empty Alembic revision was removed, the duplicate request-hash migration was
  made idempotent, and upgrade/downgrade/upgrade now passes;
- restore-drill behavior was restored to an isolated scratch database and now refuses
  a configured drill target;
- CI again runs backend, migration, frontend, security and SBOM evidence profiles;
- PDF uploads remain `pending` until a scanner attestation is recorded, with explicit
  infected/error/unavailable states and hash/policy metadata;
- the default Compose file now defines database, migration, web, worker and scheduler
  roles, and the reference image builds as a non-root user;
- zero-byte enterprise WIP files were removed because they were not imported or
  executable implementations;
- the local verification baseline is 346 backend tests passed, backend lint/typecheck,
  frontend lint/build, migration replay and Docker image build.

These changes close the checkout-stabilization defects, but they do not implement the
enterprise target. Scanner-provider selection, live restore archive execution, live
Gmail/browser proof, workspace enforcement, RLS, grounded generation, OIDC, secrets
rotation, telemetry, privacy lifecycle and independent security evidence remain open.

## 2. Current Architecture Status

### Implemented baseline

- FastAPI/PostgreSQL modular monolith with SQLAlchemy and Alembic.
- Deterministic services own authorization, approval, policy and external effects.
- PostgreSQL worker queues with leases, retry, DLQ, heartbeat and recurring-job seams.
- Gmail/fake-provider sending, Message-ID reconciliation and inbound/follow-up seams.
- Initial and follow-up approval safety slices.
- Explicit campaign batches and durable preparation operations.
- CSV/XLSX/manual/paste intake with validation, deduplication and suppression baseline.
- Next.js operator UI plus retained server-rendered operations surfaces.
- Default organization/workspace/principal/RBAC schema and initial context dependency.

### Partial implementation

- Workspace scoping: schema/context foundations exist, but most commands and queries
  remain global or use first-row assumptions.
- Attachments: validation, encryption, hash binding and MIME exist; scanning and live
  mailbox proof do not.
- Runtime: useful recovery behavior exists, but the current full suite is red and
  production rehearsal is absent.
- CI/release evidence: historical slices existed, but the current workflow does not
  enforce the documented profile.
- Deployment: a development PostgreSQL Compose file exists; a supported role-separated
  deployment does not.

### Target-only

- Controlled company research and immutable snapshots.
- Recipient envelopes, evidence atoms, ID-only plans and sentence ledger.
- Strict Grounded Message Compiler and adversarial release corpus.
- OIDC sessions, scoped service credentials and break-glass workflow.
- Secrets providers, purpose-separated keys and per-workspace rotation.
- PostgreSQL RLS and complete non-null/scoped ownership.
- OpenTelemetry contract and production runbook exercises.
- Durable privacy export/correction/deletion/workspace-removal workflows.
- Reproducible signed release chain and prior-version upgrade matrix.

### Deferred or blocked

- Hosted SaaS, billing, abuse operations, Kubernetes and HA are deferred.
- Public open-source distribution is blocked until the owner/legal license decision.
- Enterprise-preview labeling is blocked until all release gates have retained evidence.

## 3. What Was Missing From the Original Plan

The original T01-T34 roadmap covered most long-term capabilities. Its main omissions
were execution safety, status integrity and task sizing.

### 3.1 No stabilization phase

The plan began with feature and runtime work even when the working tree, migration
graph, tests, CI and recovery tooling were not trustworthy. This allowed later target
files to appear without executable implementation.

**Correction:** Phase S now blocks all later gates until the checkout is green and
recoverable.

### 3.2 No placeholder ownership/disposition task

Zero-byte source, migration, test and configuration files were not represented as a
specific planning risk. A placeholder can still break imports, Alembic, Compose or CI.

**Correction:** S01 inventories every placeholder and preserves owner work before any
removal or replacement.

### 3.3 No deterministic clock task

The plan discussed worker correctness but did not explicitly require one injected clock
through API, worker, approval, policy and retry paths. The test suite became date-dependent.

**Correction:** S03 makes wall-clock dependencies explicit and regression-tested.

### 3.4 Recovery work was too late and too broad

T31 combined containers, role separation, backup, restore, reconciliation and RPO/RTO.
It also placed restore safety in the final enterprise phase even though a safe restore
tool is required for the personal pilot.

**Correction:** S04 restores non-live drill safety now; T31 retains production packaging
and full disaster-recovery evidence later.

### 3.5 PDF scanning was treated as implemented

The task accepted file extension/MIME/magic validation as if it were malware scanning.
The upload service immediately wrote a clean state.

**Correction:** S06 defines quarantine, scanner outcomes, fail-closed behavior and scan
policy binding. T12 is now `PARTIAL`.

### 3.6 CI and release tasks were oversized

T09 and T32 combined dependency locks, backend tests, DB replay, frontend build,
unexpected skips, security scans, SBOM, provenance, version policy and upgrades. These
cannot be safely completed or reviewed as one slice.

**Correction:** the plan now requires parent-task slices for CI, scans, artifacts and
upgrade evidence.

### 3.7 No status reconciliation task

Several task headings said complete while acceptance boxes were unchecked. Readiness
also lagged manual intake and selected-batch UI implementation.

**Correction:** S08 makes status reconciliation a release-blocking task and reserves
`complete` for tasks whose Definition of Done and checkpoint pass.

### 3.8 Request-context rollout was overclaimed

T17 described every protected request as contextualized, while only the operations
router currently uses the new dependency. Other campaign, contact, import, draft,
approval, claim, audit and worker paths remain outside that boundary.

**Correction:** T17 is `PARTIAL` and must be split into dependency, protected-route
inventory and command/query capability rollout.

### 3.9 Blocked decisions were mixed with implementation

License, scanner, IdP, secrets backend, object storage and independent security review
cannot be completed from repository code alone.

**Correction:** these are explicit owner/external gates and cannot be silently assumed.

## 4. Current Gap Matrix

| Gap | Current status | Severity | Plan task |
|---|---|---:|---|
| Empty active/WIP files | Resolved in current checkout; enterprise targets remain absent | Critical | S01 |
| Broken Alembic revision discovery | Resolved; new scan-attestation migration is current head | Critical | S02 |
| Date-dependent worker tests | Resolved in tested worker/API paths; broader release evidence remains | High | S03 |
| Restore drill mutates configured DB | Isolated implementation restored; real archive/RPO/RTO evidence remains | Critical | S04 |
| CI omits mandatory profiles/wrong DB env | Workflow corrected; remote execution and pinned supply chain remain | Critical | S05/T09 |
| PDF marked clean without scanner | Fixed to pending/attested states; scanner provider remains an owner gate | High | S06/T12 |
| Compose shadowing and unbuildable image | Compose/image corrected; startup/health smoke evidence remains | High | S07/T31 |
| Stale README/readiness/task statuses | Stabilization status updated; final human review remains | High | S08 |
| Global/first-row API and service queries | Partial isolation | Critical | T17-T20 |
| Nullable workspace ownership/scoped constraints | Partial schema | Critical | T21 |
| PostgreSQL RLS | Target only | High | T22 |
| Grounding/evidence/envelope/compiler | Target only | Critical for grounding claim | T23-T27 |
| OIDC/service credentials | Target only | Critical for enterprise | T28 |
| Secrets/key rotation | Target only | Critical for enterprise | T29 |
| OpenTelemetry/SLO exercises | Target only | High | T30 |
| Role-separated production deployment/full DR | Target only | High | T31 |
| Release chain/SBOM/provenance/upgrades | Target only | High | T32 |
| Privacy lifecycle operations | Target only | High | T33 |
| Fairness/load/IdP/independent security proof | Unvalidated | Critical gate | T34 |
| Live Gmail attachment hash proof | Unvalidated external evidence | High | T13/Gate C |
| Browser selection/reload/accessibility | Unvalidated external evidence | Medium | T14-T15/Gate C |
| Root license | Blocked owner/legal decision | Release blocker | T32 |

## 5. Corrected Execution Plan

### Phase S: trustworthy baseline

Execute S01-S08 in dependency order. Do not begin enforcement migrations, strict
grounding or enterprise identity while Gate S is red.

Exit evidence:

- lint, typecheck, backend and frontend green;
- migration test runs without skip;
- Alembic history/head and replay work;
- safe scratch restore proves sending halt;
- no active zero-byte placeholders;
- CI reflects the mandatory profile;
- status documents match current code.

### Revalidate Phases A-B

The T01-T09 implementation slices are largely present, but their closure claims must be
re-earned against the stabilized checkout. Re-run focused failure/race/provider tests,
migration replay and current full checks. Close Gate A and Gate B only after human review.

### Complete Phase C

Finish scanner-backed PDF quarantine, encrypted-blob restore evidence, live allowlisted
Gmail hash proof and browser selection/reload/accessibility evidence. No real-recipient
pilot occurs before explicit owner approval.

### Enforce Phase D

Roll out authoritative workspace context vertically:

1. campaign, batch, outreach, draft, approval and send;
2. contact, import, Sheets and provider integrations;
3. jobs, recurring work, operations, audit, exports, blobs and telemetry;
4. ownership inventory/backfill preflight;
5. NOT NULL, scoped uniqueness and cross-workspace references;
6. RLS and direct-SQL negative tests.

Constraints and RLS come after application paths pass two-workspace negative tests.

### Build Phase E

Implement immutable evidence foundations before model behavior:

1. sources, snapshots, evidence atoms and ownership;
2. restricted SSRF-resistant fetcher;
3. immutable recipient envelope and evidence-ID-only plan;
4. deterministic sentence compiler and complete ledger;
5. approval/send hash replay;
6. golden, mutation, stale, cross-record and adversarial release gates.

No anti-hallucination claim is permitted. Only the bounded strict-compiler guarantee
may be evaluated.

### Build Phase F

Implement enterprise capabilities as independent vertical slices:

1. OIDC session lifecycle;
2. scoped service credentials and break-glass controls;
3. secrets-provider contract and key hierarchy;
4. resumable per-workspace key rotation;
5. PII-safe OpenTelemetry and runbook exercises;
6. role-separated deployment and full DR;
7. release policy, scans, SBOM, artifacts and provenance;
8. supported prior-version upgrade matrix;
9. privacy lifecycle operations;
10. fairness/load/IdP compatibility and independent security closure.

## 6. Decisions Required From the Owner

| Decision | Safe default until decided | Blocks |
|---|---|---|
| Root license and DCO/CLA | No public OSS release | T32/public release |
| PDF scanner/provider | Quarantine and fail closed | S06/T12/Gate C |
| OIDC provider compatibility set | Mock provider only; no enterprise claim | T28/T34 |
| Secrets backend/KMS support | Local Keychain baseline only | T29 |
| Production blob storage | Encrypted local interface, no enterprise claim | T31/T33 |
| Allowlisted mailbox/account | Fake provider only | T13/Gate C |
| Independent security reviewer | No enterprise preview | T34/Gate F |

## 7. Verification Baseline From This Audit

| Check | Result |
|---|---|
| Backend lint | Failed in current restore-drill edit |
| Backend typecheck | Passed |
| Full backend suite | 334 passed, 1 skipped, 2 failed |
| Focused tenancy/batch/operation suite | 31 passed |
| Frontend lint | Passed |
| Frontend production build | Passed |
| Alembic heads/history | Failed on empty revision file |
| Default Compose config | Failed because empty `compose.yml` is selected |
| Tracked development Compose config | Passed |
| Live Gmail/browser/restore evidence | Not validated |

These results describe the pre-stabilization audited working tree, not a release
artifact. The current post-stabilization baseline is recorded in section 1a and the
readiness matrix.

## 8. Implementation Boundary

This report and the corrected `tasks/plan.md`/`tasks/todo.md` began as planning and
status changes; Phase-S stabilization is now implemented in the dirty working tree.
The current checkout still contains staged, unstaged and untracked owner work. No
commit or staging operation was performed, and the remaining enterprise phases must
preserve that work and not overwrite it without
confirming their intended disposition.

## 9. Final Assessment

The existing plan was directionally strong and covered the correct enterprise domains.
Its main weakness was assuming a trustworthy baseline and using tasks that were too
large or too loosely evidenced. The corrected plan now separates:

- current defects that must be fixed immediately;
- implemented slices whose release evidence is still open;
- missing target implementation;
- blocked owner/legal decisions;
- external evidence that cannot be manufactured by local tests.

The next authorized implementation unit should be Phase S, not Phase D, E or F.

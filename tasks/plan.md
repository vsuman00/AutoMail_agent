# Implementation Plan: Close AutoMail Architecture and Safety Gaps

## Overview

This plan closes the gaps identified in the 2026-08-24 repository audit. Work is
ordered around the owner's actual use: first make a supervised, single-workspace
Gmail pilot safe; then complete the personal workflow; then enforce workspace and
enterprise boundaries; finally add grounded-generation and release capabilities.

This is a planning artifact only. No implementation phase starts until its preceding
human checkpoint is approved.

The detailed acceptance criteria, dependencies, likely files and verification commands
are tracked in `tasks/todo.md`. The normative product target remains
`docs/IMPLEMENTATION_PLAN.md`, while `docs/ENTERPRISE_READINESS.md` remains the
source of truth for shipped capability status.

The evidence-backed gap report for this revision is
`docs/GAP_REPORT_2026-08-29.md`.

## 2026-08-29 Audit Correction

The 2026-08-29 audit found that the roadmap covers most target capabilities, but it
does not first stabilize the current checkout. It also uses `complete` for some code
slices whose acceptance criteria, release evidence, or current regression checks are
still open. This plan therefore applies the following rules:

- `complete` means all acceptance criteria, verification, documentation and the
  relevant human checkpoint are complete; code presence alone is `implementation
  present` or `partial`;
- current working-tree placeholders are not implementation evidence;
- a red full-suite, broken migration graph, unsafe restore tool or incomplete CI
  profile blocks every later release gate;
- live Gmail, browser, restore, OIDC-provider and independent-security evidence stays
  `unvalidated` until performed in the approved environment;
- owner/legal choices such as the root license are `blocked decisions`, not coding
  defects that an implementation agent may silently choose.

Current blockers that must be closed before Phase A/B/C evidence can be trusted:

1. Alembic discovery fails because an empty migration is present.
2. The full suite has two clock-dependent failures and one skipped migration test.
3. The working-tree restore drill no longer restores into an isolated database and
   mutates the configured database instead.
4. The working-tree CI profile omits mandatory suites and uses the wrong migration
   environment variable.
5. PDF validation marks uploads `clean` without a real scanner/quarantine transition.
6. An empty `compose.yml` shadows the tracked development Compose file; the candidate
   Dockerfile is not buildable as written.
7. Workspace request context is implemented only on the operations router; campaign,
   contact, import, drafting, approval, send, audit and worker paths remain unscoped.
8. Grounding, secrets, key rotation, privacy and telemetry files in the working tree
   are zero-byte placeholders, not Phase E/F implementation.

## Scope and Release Boundaries

### Required for the owner's first real-email pilot

- hard enforcement of the global sending kill switch;
- sealed campaign-batch recipient enforcement;
- race-safe immutable approval;
- production-safe OAuth transport and cookies;
- complete Gmail pagination and cursor handling;
- deterministic unknown-provider-outcome reconciliation;
- safe worker lease ownership;
- mandatory CI evidence for migrations and frontend;
- allowlisted end-to-end Gmail pilot evidence.

### Required for a complete personal self-hosted workflow

- individually approved follow-up drafts;
- reviewed PDF attachment delivery with hash replay;
- manual/paste recruiter intake;
- recipient selection and durable operation progress in the primary UI;
- tested backup/restore and recurring inbound operation.

### Required only for enterprise self-hosted readiness

- authoritative principal/workspace authorization on every path;
- non-null workspace ownership, scoped uniqueness and RLS;
- OIDC, service accounts and secrets-provider/key-rotation support;
- strict evidence-bound message compiler;
- OpenTelemetry, reference deployment, supply-chain evidence and independent security
  review.

Hosted SaaS, billing, abuse operations, Kubernetes and high availability remain
deferred. They are not treated as defects in the personal-use release.

## Architecture Decisions

- The transactional send gate is the final authority. UI, route and configuration
  checks are defense in depth, never substitutes.
- Every send-producing command identifies one sealed `campaign_batch`; no implicit
  all-contact expansion is allowed.
- Database constraints enforce approval, idempotency and ownership invariants. Service
  checks provide useful errors but are not the only protection.
- Unknown provider outcomes are never blindly retried. They transition to an explicit
  reconciliation operation keyed by the committed send attempt.
- Gmail cursors advance only after every page and message in the claimed range is
  durably processed.
- Community mode remains one default workspace, but uses the same explicit context and
  scoped repositories as enterprise mode.
- PDF is the first attachment format. A reviewed hash and delivery mode are bound to
  approval and replayed immediately before send.
- Individual human approval remains mandatory for initial and pilot follow-up drafts.
- Next.js tasks must read the relevant local `web/node_modules/next/dist/docs/` guidance
  before code changes, as required by `web/AGENTS.md`.
- Strict mode sends only deterministic, evidence-bound propositions. Creative output is
  review-only and cannot override deterministic rejection.
- Each task is a small vertical slice and must satisfy the repository-wide Definition
  of Done before it can be checked off.

## Dependency Graph

```text
Phase S: current-checkout stabilization
  S01 classify/resolve placeholders ─> S02 migration graph
  S01 ─> S04 safe restore drill
  S01 ─> S05 mandatory CI profile
  S01 ─> S07 Compose/container truth
  S03 deterministic clocks ───────────┐
  S02 + S04 + S05 + S06 + S07 + S08 ┼─> Gate S
  S01 ─> S08 status/evidence reconcile┘

Phase A: personal send safety
  T01 kill switch ───────────────┐
  T02 sealed batch boundary ─────┤
  T03 approval concurrency ──────┼─> Gate A
  T04 OAuth transport ───────────┘

Phase B: runtime truth
  T05 Gmail pagination ──────────┐
  T06 unknown outcome ───────────┤
  T07 lease ownership ───────────┼─> T09 CI evidence ─> Gate B
  T08 operation contract ────────┘

Phase C: complete personal workflow
  T03 + T05 ─> T10 follow-up approval
  T11 attachment contract ─> T12 encrypted PDF ─> T13 Gmail attachment proof
  T14 manual/paste intake ─> T15 selected-recipient UI and operations
  T10 + T13 + T15 ─> Gate C

Phase D: workspace and authorization
  T16 authoritative RBAC ─> T17 request context
  T17 ─> T18 campaign/send scope
  T17 ─> T19 intake/integration scope
  T17 ─> T20 runtime/audit scope
  T18 + T19 + T20 ─> T21 constraint migration ─> T22 RLS ─> Gate D

Phase E: grounded generation
  T23 evidence schema ─> T24 restricted research
  T23 ─> T25 recipient envelope ─> T26 compiler and approval replay
  T24 + T26 ─> T27 adversarial evaluation ─> Gate E

Phase F: production and enterprise
  T17 + T22 ─> T28 OIDC and service credentials
  T21 ─> T29 secrets and key rotation
  T30 telemetry, T31 deployment/DR, T32 release chain
  T21 + T29 + T31 ─> T33 privacy lifecycle
  T28 + T29 + T30 + T31 + T32 + T33 ─> T34 scale/security review ─> Gate F
```

## Task List

### Phase S: Stabilize Current Evidence

- [ ] S01 Classify every working-tree placeholder as intentional implementation,
      generated evidence or abandoned WIP; preserve owner work before removal.
- [ ] S02 Restore Alembic discoverability and clean upgrade/downgrade/upgrade evidence.
- [ ] S03 Inject one clock through worker handlers and make the full suite date-stable.
- [ ] S04 Restore an isolated, non-live, send-halted backup/restore drill.
- [ ] S05 Restore mandatory backend, migration, frontend and skip-rejection CI jobs.
- [ ] S06 Implement truthful PDF quarantine/scanning state transitions.
- [ ] S07 Remove Compose ambiguity and prove reference images/process roles build.
- [ ] S08 Reconcile README, readiness status and task evidence with current behavior.

### Gate S: Trustworthy Baseline

- [ ] `make lint`, `make typecheck`, full backend tests and frontend lint/build pass.
- [ ] Alembic clean install and upgrade/downgrade/upgrade pass with no unexpected skip.
- [ ] Restore testing uses only an isolated scratch database and records send-halt proof.
- [ ] No source, migration, test or active configuration file is a zero-byte placeholder.
- [ ] Human review approves the stabilized diff before feature phases continue.

### Phase A: Personal Send Safety

- [ ] T01 Enforce the sending kill switch at execution time.
- [ ] T02 Make sealed campaign batches authoritative for outreach and jobs.
- [ ] T03 Enforce one immutable approval decision per draft under concurrency.
- [ ] T04 Make OAuth transport and state cookies environment-safe.

### Gate A: No Unintended Send

- [ ] Focused security and race tests pass.
- [ ] A disabled-send worker cannot call any provider.
- [ ] Selecting one of two contacts produces exactly one outreach and one send job.
- [ ] Human review of the send-safety diff is approved.

### Phase B: Runtime and Provider Correctness

- [ ] T05 Process every Gmail history/message page before advancing the cursor.
- [ ] T06 Unify all uncertain provider failures behind reconciliation.
- [ ] T07 Add atomic lease renewal and lost-lease cancellation.
- [ ] T08 Complete the durable operation contract.
- [ ] T09 Make frontend, migrations and unexpected-skip checks mandatory in CI
      (reopened because the current CI working tree regressed).

### Gate B: Failure-Recovery Truth

- [ ] Provider crash, pagination, worker crash and duplicate-request tests pass.
- [ ] Clean migration upgrade/downgrade/upgrade passes in the release profile.
- [ ] Backend and frontend mandatory jobs pass with zero unexpected skips.
- [ ] Human review approves the runtime failure semantics.

### Phase C: Complete Personal Workflow

- [ ] T10 Require approval for every follow-up draft (implementation present; Gate S/C
      and current full-suite evidence remain open).
- [ ] T11 Publish and enforce the PDF attachment capability contract (implementation
      present; Gate S/C and current full-suite evidence remain open).
- [ ] T12 Store, scan, encrypt and bind reviewed PDF versions (partial: validation,
      encryption and hash binding exist; real scan/quarantine and restore evidence do not).
- [ ] T13 Deliver and reconcile the exact approved PDF through Gmail (implementation
      present; live evidence pending).
- [ ] T14 Add manual and paste-grid recruiter intake through the shared importer
      (partial: intake works; workspace scoping and live UI evidence remain).
- [ ] T15 Add explicit selection and durable operation progress to the primary UI
      (implementation present; browser selection/reload evidence pending).

### Gate C: Supervised Real-Email Pilot

- [ ] One allowlisted recipient completes import, selection, draft, approval, send,
  reply/bounce handling and follow-up cancellation.
- [ ] Exact attachment bytes/hash received by the allowlisted mailbox match approval.
- [ ] Restart during preparation and polling resumes without duplicate effects.
- [ ] Backup restore leaves sending halted until reconciliation is approved.
- [ ] Owner explicitly approves the first real-recipient pilot.

### Phase D: Workspace Isolation and Authorization

- [ ] T16 Resolve capabilities from the active membership role (implementation present;
      checkpoint and full-suite evidence remain open).
- [ ] T17 Introduce authoritative principal/workspace request dependencies (partial:
      dependency and operations-router coverage exist; protected-router rollout remains).
- [ ] T18 Scope campaign, drafting, approval and sending paths.
- [ ] T19 Scope contacts, imports, Sheets and provider integrations.
- [ ] T20 Scope jobs, operations, recurring work, audit and observability.
- [ ] T21 Enforce non-null ownership and workspace-scoped constraints.
- [ ] T22 Add enterprise-profile PostgreSQL RLS and negative tests.

### Gate D: Workspace Isolation

- [ ] Community mode still operates as one default workspace.
- [ ] Cross-workspace API, service, worker, export and audit tests show zero leaks.
- [ ] Every tenant-owned row has non-null ownership after migration.
- [ ] Human security review approves authorization and migration evidence.

### Phase E: Strict Grounded Message Compiler

- [ ] T23 Add source, evidence, envelope and sentence-ledger data foundations.
- [ ] T24 Add restricted research fetching and immutable snapshots.
- [ ] T25 Build one immutable recipient envelope and ID-only content plan per draft.
- [ ] T26 Compile deterministic sentences and replay evidence at approval/send.
- [ ] T27 Add golden, mutation, cross-record and stale-evidence evaluation gates.

### Gate E: Grounding Claim

- [ ] Removing or changing evidence invalidates approval.
- [ ] Unsupported or cross-recipient facts produce zero accepted strict-mode drafts.
- [ ] Creative mode remains review-only and cannot reach the send gate.
- [ ] Owner approves the bounded grounding claim and evaluation report.

### Phase F: Production and Enterprise Self-Hosted

- [ ] T28 Add OIDC/PKCE sessions, service credentials and revocation.
- [ ] T29 Add SecretsProvider abstraction and per-workspace key rotation.
- [ ] T30 Add OpenTelemetry-compatible, PII-safe operational signals.
- [ ] T31 Add reference containers and automated backup/restore reconciliation.
- [ ] T32 Add release policy, scans, SBOM, provenance and upgrade matrix.
- [ ] T33 Add authorized, resumable privacy lifecycle operations.
- [ ] T34 Validate fairness, scale, supported IdPs and independent security closure.

### Gate F: Enterprise Preview

- [ ] All gates in `docs/ENTERPRISE_READINESS.md` have linked evidence.
- [ ] Supported deployment and upgrade matrices are published and rehearsed.
- [ ] Independent security findings are closed or formally accepted.
- [ ] Owner approves the enterprise-preview label.

## Required Task Splits Before Implementation

The following original tasks are larger than one safe implementation session. They
must be executed as the listed vertical slices while retaining their original task ID
as the parent gate:

| Parent | Required slices |
|---|---|
| T09 | Python lock/update policy; backend/DB CI; frontend CI; secret/dependency/license/SAST policy |
| T12 | quarantine state machine; scanner adapter/fail-closed policy; encrypted-blob restore fixture |
| T17 | request-context dependency; protected-route inventory; command/query capability rollout |
| T21 | ownership inventory/preflight; NOT NULL backfill contract; scoped uniqueness/composite references |
| T28 | OIDC sessions; scoped service credentials; break-glass/revocation workflow |
| T29 | secrets-provider contract; purpose/workspace key hierarchy; resumable key rotation |
| T31 | buildable image; role-separated Compose; encrypted backup; isolated restore/reconciliation |
| T32 | release/version policy; scans/SBOM; immutable artifacts/provenance; prior-version upgrade matrix |
| T33 | retention/export; correction/deletion; workspace removal and backup-expiry reconciliation |

Each slice gets its own tests and may touch at most one vertical behavior. The parent
task closes only when every slice and its shared checkpoint pass.

## Verification Strategy

Every task runs focused tests first, then the relevant shared checks:

```bash
make lint
make typecheck
make test
cd web && npm run lint
cd web && npm run build
```

Database tasks also run the clean migration replay with
`AUTOMAIL_TEST_DATABASE_URL` set. Provider tasks use fake providers by default and an
explicit allowlisted mailbox only at a human-approved gate. Security and tenant tasks
must include negative tests, not only successful-path tests.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Existing all-contact behavior is relied on by tests/UI | Critical unintended recipients | Change one vertical send path at a time and lock recipient-count tests first |
| A kill-switch check exists only outside the worker | Critical external side effect | Enforce inside the transactional send command and test provider call count |
| Migration contracts tighten before paths are scoped | Upgrade outage or orphaned data | Expand, verify/backfill, then contract in a separate migration |
| Gmail cursor advances over unprocessed pages | Missed replies and unsafe follow-ups | Page fully, durably dedupe, advance cursor last |
| Provider crash occurs after external acceptance | Duplicate email | Persist attempt first and reconcile by stable Message-ID/request ID |
| Lease loss during a long side effect | Duplicate processing | Atomic compare-and-renew plus handler cancellation on lease loss |
| Enterprise work delays the personal-use release | No usable product | Stop after Gate C unless enterprise work is explicitly approved |
| “Grounded” becomes an absolute truth claim | Misleading product guarantee | Retain bounded compiler language and adversarial release evidence |
| Security/release tooling creates noisy false confidence | Unsafe release | Define mandatory profiles, forbid unexpected skips and retain artifacts |

## Open Decisions and Defaults

- **Attachment format:** default to PDF only for the first release; owner approval is
  required before T11.
- **Follow-up approval:** default to individual human approval for every pilot follow-up.
- **Community storage:** default to encrypted local blob storage behind an interface;
  enterprise object storage is added later.
- **Primary UI:** default to Next.js as canonical and retain Jinja/HTMX as an operations
  fallback until a separate deprecation decision.
- **Open-source license:** remains blocked on owner/legal selection; do not publish an
  open-source release before that choice.
- **Enterprise identity:** standards-compliant OIDC first; SAML and SCIM remain deferred.
- **Hosted SaaS:** remains deferred and requires a separate architecture, privacy,
  billing and abuse-operations decision.

## Plan Approval Rule

Approval is phase-specific. Approval of this plan authorizes planning only. Before
implementation, the owner should approve Phase A explicitly. Completion of a gate does
not automatically authorize the following phase.

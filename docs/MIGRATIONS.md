# Database Migration and Upgrade Policy

**Status:** Target policy for stable self-hosted releases

## Principles

- Schema/data migration is a product feature.
- Back up and verify restore prerequisites before risky upgrades.
- One migration actor holds an advisory lock.
- Long backfills are resumable, observable, bounded and do not hide in startup.
- External Gmail effects cannot be rolled back with the database.
- Downgrade is not assumed; document rollback or forward-fix/restore explicitly.

## Release compatibility

Each release publishes:

- application and schema version;
- supported source versions and upgrade path;
- PostgreSQL/runtime requirements;
- expected lock/disk/time impact;
- backup/preflight requirements;
- rolling compatibility, if any;
- rollback/forward-fix procedure;
- changes that invalidate drafts/approvals/evidence/policy.

Skipping unsupported versions is refused with a safe message.

## Expand–migrate–contract

For multi-step/high-risk changes:

1. **Expand:** add compatible tables/columns/indexes; old code still works.
2. **Dual behavior:** write/read compatibility where required and observable.
3. **Backfill:** chunk by stable key/workspace; checkpoint; verify counts/hashes.
4. **Enforce:** constraints/non-null/RLS after validation.
5. **Promote:** all supported processes use new representation.
6. **Contract:** remove old fields in a later release after deprecation window.

Avoid long table rewrites/locks. Use concurrent indexes when appropriate and document
transactional limitations.

## Workspace migration

The current single-user database migrates by creating one organization/workspace and
membership, adding nullable workspace scope, deterministic backfill/verification, then
non-null/scoped constraints and RLS. Normal operation cannot enable workspace-aware
mode until every owned row/job/audit/blob has scope.

## Safety-critical migration behavior

Changes to recipient, company, target role, candidate profile, research/evidence,
resume, policy, compiler, template/voice or content hashes define whether pending
drafts/approvals are stale. Conservative default: invalidate and require review.

Queue payload migrations preserve schema version and idempotency semantics. In-flight
unknown provider outcomes are reconciled before destructive change.

## Preflight

- supported source schema/application;
- migration lock availability;
- recent verified backup and key access;
- database/object-store reachability and free capacity;
- no unresolved recovery run;
- sending halt where required;
- worker/web compatibility and drain strategy;
- provider-outcome/inbound cursor snapshot;
- migration dry-run/estimate for enterprise profile.

## Failure and recovery

Migration records stable step/progress/error. On failure:

- keep/enter sending halt if safety interpretation may be uncertain;
- do not rerun non-idempotent data steps blindly;
- resume from checkpoint or apply documented forward fix;
- restore only with matching application/blob/key state;
- after restore, reconcile provider outcomes, cursors, jobs, scheduler and safety
  controls before operator resume.

## Tests

- upgrade from every supported released fixture;
- idempotent interrupted/resumed backfill;
- constraint/RLS verification and cross-workspace denial;
- object/database reference integrity;
- old/new process compatibility when rolling is claimed;
- backup/restore current binaries and schema;
- approval/hash/audit interpretation;
- production-scale representative lock/time/disk test before enterprise promotion.

## Ownership

Each migration identifies owner, risk, expected duration, telemetry, runbook, rollback/
forward-fix and release gate. `alembic upgrade head` on a clean database is necessary
but not sufficient evidence.
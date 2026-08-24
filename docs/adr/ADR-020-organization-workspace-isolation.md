# ADR-020: Organization and workspace isolation boundary

- **Status:** Accepted target — not implemented
- **Depends on:** ADR-019
- **Defines target:** ARCHITECTURE identity boundary; DATA_MODEL §§11–12

## Context

A `user_id` column and role string do not establish tenant isolation. Current routes
and services contain global/first-row queries. Self-hosted-first software needs a
stable ownership root now so enterprise self-hosting and any future SaaS do not require
re-rooting contacts, campaigns, jobs, integrations and audit.

## Decision

1. `organization` is the customer/account boundary; `workspace` is the operational
   data and policy boundary.
2. All tenant-owned data has non-null `workspace_id`.
3. Human/service identity is a `principal`; access is through workspace membership,
   roles and named permissions.
4. Request context derives principal/workspace from authenticated identity and
   authorized selection, never trusts an arbitrary body field.
5. Application commands/queries and repositories require scoped context. Unscoped
   access is privileged migration/recovery behavior only.
6. Jobs, operations, outbox/inbox, idempotency, caches, blobs, audits and telemetry
   preserve workspace identity.
7. Composite constraints/foreign keys prevent cross-workspace relationships where
   practical. PostgreSQL RLS is enterprise defense in depth.
8. Self-hosted default seeds one organization/workspace and uses the same path.
9. Cross-workspace negative tests are release blockers before enterprise or SaaS
   claims.
10. Suppression is workspace/identity scoped by policy; a future hosted operator may
    maintain a separate abuse-prevention layer without exposing tenant data.

## Consequences

- Existing tables and queries require staged backfill and scope enforcement.
- Authorization moves from UI/route conventions to service commands.
- Cache/metric/error design must avoid PII while retaining internal scope.
- RLS bypass roles are restricted to migration/backup and never serve API traffic.

## Rejected alternatives

- **User as tenant root:** insufficient for teams, service accounts and multiple
  workspaces.
- **Application filtering only:** one missed query can expose data; defense in depth is
  required.
- **RLS only:** does not replace correct application authorization or job context.

## Exit criteria

All owned tables are non-null scoped; APIs/services/workers enforce permissions;
cross-workspace fixtures fail closed; RLS policies pass integration tests in the
enterprise profile; and no global first-row lookup remains in normal operation.
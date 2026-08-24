# ADR-019: Self-hosted first, SaaS-ready product boundary

- **Status:** Accepted target — not fully implemented
- **Supersedes:** ADR-010
- **Amends:** ADR-017
- **Defines target:** ARCHITECTURE product/deployment/open-source boundaries

## Context

AutoMail is intended for public open-source distribution and serious self-hosted use.
The current implementation is a personal, local, single-user system. Building hosted
multi-tenancy immediately would add identity, isolation, privacy, abuse, billing and
SRE risk before the core product is proven; retaining local-only assumptions would
require a later schema and authorization rewrite.

## Decision

1. The supported product direction is **self-hosted first**.
2. The default/community profile creates one organization and workspace but uses the
   same workspace-scoped application interfaces as enterprise profiles.
3. Enterprise self-hosting is a target profile with OIDC, RBAC, secret-manager,
   external PostgreSQL/blob storage, OpenTelemetry and tested operations.
4. The data model, request context, jobs, audit, idempotency and encryption boundaries
   are SaaS-ready through explicit organization/workspace scope.
5. Hosted multi-tenant SaaS remains deferred and cannot be claimed without a separate
   threat model, privacy/legal review, abuse operations, isolation/load evidence,
   billing/quotas and SRE ownership.
6. Zero recurring cost remains a community deployment option, not a global enterprise
   architecture constraint.
7. Documentation must distinguish implemented, partial, target, deferred and blocked
   capabilities.

## Consequences

- Tenant/workspace scope is introduced before broad feature expansion.
- Community operation remains simple but follows the durable production code path.
- Enterprise adapters and deployment profiles can evolve without microservices.
- Some current `user_id`, first-row lookup, local keychain and API-token assumptions
  require migration.
- Open-source release still requires an explicit license and governance decisions.

## Rejected alternatives

- **Hosted SaaS immediately:** disproportionate security/operations scope.
- **Permanent single-user schema:** creates a costly later re-root and false SaaS
  readiness.
- **Microservices for enterprise appearance:** increases failure modes without solving
  identity, evidence or operations.

## Exit criteria

The ADR is implemented when the default self-hosted installation runs through a seeded
organization/workspace; all owned records/commands/jobs are scoped; community and
enterprise profiles are documented/tested; and the product makes no hosted-SaaS claim.
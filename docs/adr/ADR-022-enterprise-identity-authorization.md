# ADR-022: Enterprise identity and authorization

- **Status:** Accepted target — not implemented
- **Depends on:** ADR-019, ADR-020
- **Defines target:** ARCHITECTURE §8 and THREAT_MODEL.md §§6–8

## Context

A single shared API token is suitable only for a local/community profile. Enterprise
self-hosting requires attributable users, teams, least privilege, revocation and safe
browser/API behavior.

## Decision

1. Enterprise human authentication uses OIDC Authorization Code + PKCE with secure
   sessions, state/nonce/audience/issuer validation and CSRF protection.
2. Local bootstrap/break-glass access is separately controlled, rotated and audited.
3. Service accounts use hashed, scoped, expiring credentials; plaintext is shown once.
4. Authorization uses named capabilities in application command/query boundaries.
5. Roles provide workspace-scoped defaults: owner/admin/operator/reviewer/auditor.
6. Every audit event identifies authenticated principal, workspace and delegated
   service where applicable.
7. Sensitive operations can require step-up or dual control by workspace policy.
8. UI visibility is not authorization; workers re-authorize/re-evaluate current policy
   at execution.
9. SAML/SCIM are compatibility targets only after demand and interoperability testing.

## Consequences

- Current fixed actor and role-string behavior must be replaced.
- Session, membership, permission and service-credential models are added.
- Self-hosted operators configure an IdP or explicitly accept the community profile.
- Account/IdP outages need break-glass and recovery runbooks.

## Rejected alternatives

- **Shared token for enterprise:** no attribution, weak revocation and over-broad access.
- **Authorization only in routes/UI:** bypassable by workers and alternate transports.
- **Build a password/MFA IdP:** unnecessary security ownership; delegate to OIDC.

## Exit criteria

OIDC/session/service-account flows pass security tests; every command has a permission;
cross-workspace/object authorization tests pass; audit attribution is complete; and
local-token mode cannot be accidentally advertised or enabled as enterprise auth.
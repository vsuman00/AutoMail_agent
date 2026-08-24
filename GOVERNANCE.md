# Project Governance

## Status

AutoMail is currently maintainer-led and pre-1.0. This document defines the intended
transparent decision process; it is not a promise of staffed enterprise support.

## Roles

- **Maintainer:** merges releases and owns repository/security administration.
- **Reviewer:** trusted contributor with review responsibility in a domain.
- **Contributor:** submits issues, documentation, tests or code.
- **Security reporter:** uses the private process in `SECURITY.md`.

Named maintainers/reviewers should be published before a stable release.

## Decision process

1. Routine bug/documentation changes use normal review.
2. Cross-cutting architecture, compatibility, safety, security, tenant, provider,
   model/prompt/policy or dependency decisions require an ADR.
3. ADR states: `Proposed`, `Accepted target`, `Accepted/implemented`, `Deprecated`,
   `Superseded`, `Rejected`.
4. Accepted target does not imply implementation; capability status is updated only
   with evidence.
5. Superseding ADRs link both directions and explain migration/compatibility impact.
6. Maintainer makes the final decision until a broader governance model is adopted,
   and records significant dissent/tradeoffs in the ADR.

## Safety and security review

At least one explicit safety/security review is required for changes to:

- recipient/sender/approval/send/suppression/reply behavior;
- workspace scope, identity or authorization;
- secrets, encryption, retention or exports;
- research/network/tool/plugin authority;
- grounded compiler, evidence, model/prompt/policy;
- migrations, backups, release infrastructure.

Emergency security fixes may merge under embargo and document the full rationale after
coordinated disclosure.

## Releases

Stable releases require the gates in `docs/IMPLEMENTATION_PLAN.md` and publish status,
migrations, compatibility, evaluation, threat-model delta, known limitations, SBOM
and release provenance as implemented.

## Contributions and licensing

The project is not legally open source until O9 adds a root LICENSE. Before accepting
external contributions, choose and document DCO or CLA (O10), ownership of contributed
content, and third-party dependency/license policy.

## Changes to governance

Governance changes use a public proposal and maintainer approval. Future growth may add
a technical steering group, voting rules and conflict-of-interest policy; do not claim
community governance before those roles actually exist.
# Contributing to AutoMail

Thank you for helping build a safe, evidence-grounded outreach platform.

## Before contributing

The project is pre-1.0. Read:

- `docs/ARCHITECTURE.md`
- `docs/ENTERPRISE_READINESS.md`
- `docs/AGENT_SAFETY.md`
- `docs/THREAT_MODEL.md`
- `docs/DECISIONS.md`
- relevant ADRs in `docs/adr/`

A root open-source license has not yet been selected (DECISIONS O9). Until it is
published, source availability does not grant open-source reuse rights. Contribution
attestation (DCO/CLA, O10) must also be selected before accepting external code.

## Development rules

1. Never use real recruiter addresses, resumes, credentials or inbox content in tests,
   fixtures, issues or pull requests.
2. Development uses fake email/Sheets/model providers. Staging real-provider tests use
   only explicitly allowlisted inboxes controlled by the tester.
3. Agents propose; deterministic services authorize and execute.
4. No unsupported factual proposition may become send-eligible in strict mode.
5. UI/API routes cannot bypass application commands, workspace authorization or the
   transactional send gate.
6. New side effects require idempotency, failure injection, audit and recovery tests.
7. Schema changes need migration/backfill/compatibility/restore plans.
8. Capability status and docs change with behavior; do not advertise targets as shipped.

## Change categories

Open an architecture proposal/ADR before implementing:

- product/deployment/tenant boundary changes;
- authentication/authorization or cryptography;
- send/suppression/reply/provider semantics;
- model/prompt/compiler/evidence policy;
- new research/source/plugin capability;
- incompatible API/job/schema behavior;
- required paid/external dependencies.

Bug fixes that restore an existing accepted invariant usually do not need a new ADR,
but should reference the governing one.

## Local quality checks

Current commands:

```bash
make bootstrap
make lint
make typecheck
make test
```

The enterprise implementation plan adds frontend build/test, mandatory PostgreSQL
integration/failure/security profiles, migration fixtures, agent evaluation and
supply-chain checks. A local pass does not replace CI.

## Pull request expectations

- clear problem and scope;
- linked issue/decision/ADR;
- current vs target capability impact;
- security/privacy/tenant/migration analysis;
- tests including negative/failure cases;
- telemetry and stable errors for operational behavior;
- documentation/OpenAPI/status update;
- screenshots only with synthetic data;
- no unrelated generated/vendor files.

## Agent/model contributions

Include prompt/schema/compiler/model/policy versions, evaluation corpus digest and
results. A better-looking sample is not sufficient. Safety regressions, unsupported
proposition acceptance, cross-record leakage, and provider data policy are release
criteria.

## Provider adapters

Adapters must declare capabilities and pass the versioned contract suite. Do not add
untrusted plugin loading, broad secret access or arbitrary network tools through an
adapter contribution.

## Conduct and security

Follow `CODE_OF_CONDUCT.md`. Report vulnerabilities privately according to
`SECURITY.md`.
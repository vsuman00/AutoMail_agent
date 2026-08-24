# Security and Abuse Threat Model

**Status:** Normative target; review on every trust-boundary or deployment change

**Scope:** community and enterprise self-hosted profiles

**Out of scope:** hosted SaaS until separately approved

> Community-production and enterprise profiles remain targets. This document defines
> required controls, not proof that they are implemented; see
> [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md).

## 1. Security objectives

1. No message is sent outside an authorized, audited, idempotent command path.
2. No user/workspace can read or mutate another workspace's data.
3. Agent, research, spreadsheet, inbound-email, and plugin inputs cannot alter policy,
   recipient, sender, attachment, rate, or authorization.
4. OAuth credentials, encryption keys, PII, resumes, and message bodies are minimized,
   encrypted, access-controlled, redacted from telemetry, and rotatable.
5. Suppression, replies, safety halts, and unknown provider outcomes fail safe.
6. Restore, migration, provider failure, and partial execution do not cause duplicate
   or uncontrolled sending.
7. Operators can detect, contain, investigate, and recover from incidents.

## 2. Protected assets

- recruiter/contact PII and provenance;
- candidate profile, claims, resumes, and voice samples;
- company research snapshots and source policy;
- message drafts, approvals, inbound excerpts, and conversation metadata;
- Gmail/Sheets OAuth tokens and LLM/provider credentials;
- API/service-account credentials, sessions, and OIDC mappings;
- encryption KEKs/DEKs and HMAC keys;
- suppression records and legal/compliance decisions;
- audit events, policy bundles, prompt/model versions, and release artifacts;
- backups and object-storage blobs.

## 3. Actors

- installation administrator;
- workspace owner/admin;
- operator, reviewer, auditor, and integration service account;
- recruiter/contact receiving email;
- external email, Sheets, research, identity, and model providers;
- contributor/plugin author;
- attacker with network access, compromised account, malicious input, dependency, or
  local-host access;
- honest-but-faulty operator, model, source, or provider.

## 4. Trust boundaries

```text
Browser / API client
        |
   TLS + identity
        v
API/control plane ---- policy/authz ---- PostgreSQL
        |                                   |
        | commands                          | job/outbox/inbox
        v                                   v
Workers / scheduler ---------------- provider adapters
        |                 |                 |
        v                 v                 v
Research fetcher      LLM gateway       Gmail / Sheets
        |
        v
Untrusted public content
```

The web process, worker, scheduler, research fetcher, and provider adapter can share a
codebase while retaining distinct process identities, credentials, egress policies,
and least-privilege roles.

## 5. Threat register

| ID | Threat | Primary controls | Residual / validation |
|---|---|---|---|
| T01 | Wrong recipient or cross-row draft | immutable recipient envelope, one-contact jobs, content hash, send-gate replay | adversarial row-swap tests |
| T02 | Unsupported/hallucinated claim | Grounded Message Compiler, sentence ledger, evidence scope/freshness | source itself may be wrong; human review |
| T03 | Prompt injection from sheet/job/site/inbound | treat as data, no direct tools, closed schemas, echo checks, deterministic policy | red-team corpus per AGENT_SAFETY.md |
| T04 | Cross-workspace data access | workspace context, repository filters, FK/unique scope, PostgreSQL RLS, authz tests | RLS bypass limited to migration/admin roles |
| T05 | Broken object-level authorization | command/query permission checks, opaque ids, negative tests | centralized policy review |
| T06 | OAuth/token theft | secrets provider, encrypted custody, least scopes, rotation, no logs | provider-side revocation runbook |
| T07 | Master-key compromise | KEK/DEK envelope encryption, separate HMAC keys, rotation/versioning | self-hosted operator controls root environment |
| T08 | SSRF/research egress abuse | isolated fetcher, DNS/IP/redirect checks, host policy, network egress deny, limits | DNS rebinding and redirect tests |
| T09 | Stored XSS from research/email/sheet | sanitize on ingest, escape on render, CSP, no active HTML | browser security tests |
| T10 | Spreadsheet formula/CSV injection | parse as data, neutralize exports, no formula execution | malicious workbook fixtures |
| T11 | Malicious attachment | type/magic/size checks, scan/quarantine, encrypted storage, no execution | scanner outage fails closed by policy |
| T12 | Duplicate sends after crash | idempotency keys, unique attempts, unknown-outcome reconcile, outbox/inbox | provider-specific reconciliation tests |
| T13 | Reply race with follow-up | recurring poll, lock/send gate, inbound existence check, transactional cancel | real-mailbox race rehearsal |
| T14 | Rate-limit/abuse bypass | workspace/identity/domain/campaign buckets, hard ceilings, approval policy | admin expansion is audited |
| T15 | Audit deletion/tampering | append-only application permissions, hashes/export, restricted retention jobs | DB superuser remains trusted in self-hosted mode |
| T16 | Backup exfiltration | encrypted backup, separate key custody, access controls, restore audit | periodic restore + exposure review |
| T17 | Dependency/build compromise | lockfiles, review, SAST/dependency/secret scan, SBOM, signed provenance/images | release process gate |
| T18 | Malicious plugin/provider | versioned capability contract, allowlist, least privilege, isolation; no trusted in-process third-party code by default | plugin signing/sandbox policy |
| T19 | Session/API credential replay | short sessions, secure cookies, CSRF, token hashes/scopes/expiry, rotation | local API-token mode restricted to community profile |
| T20 | Denial/cost exhaustion | quotas, input/token/queue limits, circuit breakers, budgets, backpressure | per-workspace noisy-neighbor tests before SaaS |
| T21 | Privacy leakage to LLM | data classification, minimum payload, provider policy/region, local-model option | provider contract is an external dependency |
| T22 | Unsubscribe/suppression bypass | global/workspace policy, hash retention, every-path send gate | security invariant tests |
| T23 | Unsafe restore or migration | global halt, migration lock, reconciliation checklist, rollback/restore plan | supported-version upgrade tests |
| T24 | Insider/operator misuse | RBAC, dual control for high-risk changes, audit, scoped exports | self-hosted owner remains ultimate authority |
| T25 | Email/domain confusables | Unicode normalization, IDNA, canonical display, review warnings | human verification for ambiguity |

## 6. Authentication target

### Community local profile

A bootstrap administrator and a high-entropy API token may be supported when bound to
localhost or a protected private network. It is not the enterprise identity model.

### Enterprise profile

- OIDC Authorization Code + PKCE;
- secure, HttpOnly, SameSite cookies and CSRF protection;
- issuer/audience/nonce/state validation;
- group-to-role mapping with explicit default deny;
- local break-glass account with protected recovery and audit;
- optional MFA enforced by the identity provider;
- service accounts with hashed, scoped, expiring credentials;
- session and credential revocation.

SAML/SCIM are compatibility targets only if demand justifies them. Do not claim them
before implementation and interoperability testing.

## 7. Authorization target

Roles are workspace-scoped:

| Role | Typical capabilities |
|---|---|
| Installation admin | deployment, providers, recovery; no implicit message-body access unless granted |
| Workspace owner | policy, identity, users, exports, deletion |
| Admin | configuration and membership except ownership/destructive recovery |
| Operator | campaigns, queues, controls, imports, operational actions |
| Reviewer | research/claim/draft decisions and approve/queue according to policy |
| Auditor | read audit/config/status; restricted PII/body access |
| Service account | explicitly scoped machine operations |

Permissions are named capabilities, not role strings spread through route code.
Authorization occurs in the service/command boundary, not only the UI.

High-risk actions may require step-up or dual control in enterprise policy: expanding
send caps, disabling suppression, exporting PII, rotating keys, clearing global halts,
changing model/source policy, or approving large batches.

## 8. Tenant/workspace isolation

- every tenant-owned record has non-null `workspace_id`;
- composite unique/index/FK constraints include workspace where identity is scoped;
- request/job/audit/provider contexts carry workspace id explicitly;
- repositories require a workspace context; unscoped access is privileged and rare;
- PostgreSQL RLS is defense in depth for supported enterprise deployments;
- object/blob paths and encryption DEKs are workspace-scoped;
- caches, metrics labels, idempotency keys, exports, backups, and logs cannot collapse
  workspace identity;
- background jobs re-authorize and re-load workspace policy at execution time;
- negative cross-workspace tests cover every API, worker handler, export, and provider.

The self-hosted default seeds one organization/workspace but uses the same code path.
Hosted SaaS remains deferred until isolation is independently assessed under load.

## 9. Cryptography and secret custody

Current Fernet/keyring support is a community baseline. Enterprise target:

- `SecretsProvider` interface: OS keychain, Docker/Kubernetes secret file, Vault/KMS;
- environment plaintext secrets allowed only in development/test;
- versioned KEK/DEK envelope encryption with per-workspace DEKs;
- distinct keys for encryption, deterministic lookup/HMAC, OAuth state, sessions, and
  backup encryption;
- online rotation with dual-read/new-write migration and audited completion;
- no secret values in config dumps, errors, metrics, traces, or audit details;
- documented loss/compromise/revocation procedures;
- named KEK/backup-key custodians, break-glass recovery, separation of normal and backup
  access, and periodic recovery/access review;
- no claim of escrow/recoverability unless an operator has tested the configured key
  custody path.

Cryptography is not a substitute for host, database, and backup access control.

## 10. Research security

The research fetcher should be separately deployable with no Gmail token, no database
write role beyond a narrow result interface, and restricted outbound network policy.
It stores immutable source metadata and sanitized content; raw active content is never
rendered in the operator UI. Private-person enrichment and unrestricted scraping are
out of scope.

## 11. Supply-chain requirements

Release pipeline target:

- pinned/locked Python and Node dependencies;
- automated dependency, license, secret, SAST, and container scans;
- generated SBOM for packages/images;
- minimal non-root image, read-only root filesystem where practical;
- signed tags, artifacts, images, checksums, and provenance;
- protected release workflow and two-person review;
- documented supported versions and coordinated vulnerability disclosure;
- reproducible or at least hermetic build inputs;
- migration compatibility tests from supported prior releases.

## 12. Privacy and retention

- classify PII, credentials, message content, research, audit, and telemetry;
- collect the minimum required for the configured workflow;
- configurable retention with legal/suppression exceptions;
- export/correction/deletion workflows scoped to workspace and authority;
- suppression hashes survive contact deletion according to policy;
- no unrelated personal inbox messages are stored;
- provider/model data processing and region are operator-visible;
- audit access to sensitive content is explicit and itself audited.

This architecture enables compliance work; it is not a compliance certification.

## 13. Incident response

Severity and runbooks cover:

- unauthorized/duplicate/wrong-recipient send;
- cross-workspace access;
- credential/key exposure;
- prompt/model safety regression;
- malicious research source;
- provider compromise/outage;
- data corruption/loss and unsafe restore;
- dependency/release compromise.

Immediate controls: global/workspace/provider/model/source/campaign halts, token
revocation, evidence invalidation, queue quarantine, artifact rollback, preservation
of audit evidence, and recipient/suppression remediation.

A supported release must name incident commander/PSIRT ownership, private escalation
and operator/customer communication channels, evidence-preservation rules, status
update cadence, applicable notification-decision owner, and post-incident review. The
software cannot determine legal breach-notification duties; self-hosted operators own
their assessment and notifications.

## 14. Review cadence

Review this threat model:

- before every minor release with a boundary change;
- before enabling a new provider, model, source type, plugin, or deployment profile;
- after a security or wrong-send incident;
- before any hosted SaaS pilot;
- at least annually for a maintained enterprise release line.

Enterprise operators also define periodic membership/service-account/privileged-access
reviews and tenant fairness/noisy-neighbor load tests. SaaS promotion requires
independent isolation and abuse testing rather than relying on this self-hosted model.

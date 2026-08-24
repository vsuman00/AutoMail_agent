# AutoMail Architecture

**Architecture version:** 4.0 enterprise target

**Product target:** open-source, self-hosted first; SaaS-ready by design, not claim

**Current capability status:** [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md)

**Normative companions:** [AGENT_SAFETY.md](AGENT_SAFETY.md),
[DATA_MODEL.md](DATA_MODEL.md), [THREAT_MODEL.md](THREAT_MODEL.md),
[OPERATIONS.md](OPERATIONS.md), [API.md](API.md),
[MIGRATIONS.md](MIGRATIONS.md), [EXTENSIONS.md](EXTENSIONS.md),
[COMPLIANCE.md](COMPLIANCE.md), [DECISIONS.md](DECISIONS.md),
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), and [adr/](adr/)

## 1. Executive position

AutoMail is not an autonomous browser that sends model-generated email. It is:

> A policy-controlled outreach platform in which deterministic services own identity,
> evidence, authorization, eligibility, approval, scheduling, sending, suppression,
> and recovery, while narrowly scoped agents propose research facts, match plans,
> grounded message structure, and advisory classifications.

The reference product is self-hosted. Community users can run one organization and
workspace locally or in containers. Enterprise self-hosted installations add OIDC,
RBAC, secret-manager, external telemetry/storage, and stronger isolation. The domain,
request, job, audit, and encryption boundaries are designed so hosted SaaS can be
implemented later without re-rooting every table; hosted SaaS is not a current claim.

## 2. Architecture status and honesty

Architecture documents describe both current and target behavior. Every capability is
labeled according to [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md):
`IMPLEMENTED`, `PARTIAL`, `TARGET`, `DEFERRED`, or `BLOCKED`.

The following statements are prohibited until their gates pass:

- “the agent cannot hallucinate”;
- “enterprise-ready” or “highly available”;
- “fully compliant” with a law or certification;
- “open source” without an approved root LICENSE;
- “multi-tenant” merely because a `user_id` column exists;
- “resume attached” when only an attachment identifier is stored;
- “automatic follow-up/reply handling” without recurring-job health.

## 3. Product and deployment boundaries

### 3.1 Target product scope

The list below is the approved target, not a shipped-feature list; consult
[ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md) for each capability's current
status.

- recruiter intake by manual form, paste grid, CSV/XLSX, and Google Sheets;
- validation, provenance, deduplication, suppression, jurisdiction policy;
- candidate profile, verified claims, resumes, voice profiles, and target roles;
- controlled public-company/job research with immutable evidence;
- strict grounded message planning and compilation;
- human review, revision, approval, and queued send;
- Gmail provider, threading, reconciliation, DSN/reply handling, follow-ups;
- audit, safety controls, rate limits, observability, backup/restore, retention;
- self-hosted community and enterprise deployment profiles;
- provider/model/source adapters through versioned contracts.

### 3.2 Out of scope for the current target

- harvested or purchased contact lists without provenance;
- private-person enrichment, LinkedIn/people-search scraping, or unrestricted crawling;
- autonomous job applications, negotiation, or human-recruiter replies;
- domain rotation, deliverability evasion, fake identity, or suppression bypass;
- open/click surveillance by default;
- arbitrary agent tools, shell, filesystem, secrets, or direct Gmail access;
- untrusted in-process plugins;
- hosted multi-tenant SaaS, billing, and public webhook infrastructure;
- compliance/certification claims without separate evidence.

## 4. Non-negotiable invariants

1. **Agents propose; services execute.** Model output is untrusted structured data.
2. **One immutable recipient envelope per job.** No multi-recipient model context in
   strict mode.
3. **No unsupported factual proposition.** Send-eligible facts compile from active,
   scope-compatible evidence and appear in a complete sentence ledger.
4. **Human approval binds exact bytes and context.** Subject, body, recipient, sender,
   attachments/links, envelope, evidence set, policy, and versions are immutable.
5. **Transactional pre-send replay.** Suppression, reply, approval, evidence, policy,
   rates, identity, attachment, safety controls, and campaign state are checked at the
   final command boundary.
6. **Global/workspace suppression dominates.** Deletion or re-import cannot resurrect
   an opt-out or hard-bounce target contrary to policy.
7. **Unknown provider outcome is not retryable.** Reconcile by stable identifiers.
8. **Database is operational truth.** Sheets/files are import/export surfaces.
9. **Default deny.** Unknown jurisdiction, identity, evidence, source, model, role,
   authorization, or provider outcome does not proceed.
10. **Every side effect is idempotent and auditable.** Request retries and worker
    redelivery cannot duplicate sends.
11. **Environment isolation is enforced.** Development uses fake send providers;
    staging uses recipient allowlists; production starts with sending disabled.
12. **Restores and unsafe migrations halt sending.** Reconciliation and operator
    confirmation are required before resume.

## 5. System context

```mermaid
flowchart TB
    U[Candidate / Operator / Reviewer] --> WEB[Web UI]
    C[CLI / API client] --> API[Versioned API]
    IDP[OIDC Identity Provider] --> API
    WEB --> API
    API --> AUTH[Identity + Authorization]
    API --> CMD[Application Commands / Queries]
    CMD --> DB[(PostgreSQL)]
    DB --> W[Workers]
    DB --> S[Scheduler]
    W --> R[Restricted Research Fetcher]
    W --> L[LLM Gateway]
    W --> E[Email Provider Adapter]
    W --> SH[Sheets Adapter]
    R --> PUB[Allowlisted Public Sources]
    E --> G[Gmail]
    SH --> GS[Google Sheets]
    API --> O[Object / Encrypted Blob Storage]
    W --> O
    API --> OT[OpenTelemetry]
    W --> OT
    S --> OT
```

The API never performs long-running research/model/send work inside a user request.
It validates authority, persists a command/job and operation record, then returns a
durable operation id.

## 6. Architectural style

Use a modular monolith with separate process roles and explicit ports/adapters.
Strong transactions matter more than microservice independence for approval, send,
suppression, reply, and audit invariants.

```text
app/
  api/             HTTP transport and versioned contracts
  application/     commands, queries, orchestration, authorization boundaries
  domain/          entities, state machines, policy types, pure invariants
  services/        deterministic business services (migration target from current)
  agents/          typed proposal clients; no side-effect authority
  providers/       Gmail/email, model, Sheets, identity, secrets, storage adapters
  research/        source policy, fetch/extract/evidence pipeline
  workers/         leases, handlers, scheduler, outbox/inbox, DLQ
  db/              repositories, scoped sessions, models, migrations, RLS policy
  observability/   logs, metrics, traces, audit integration
  ui/              legacy/local server-rendered surface if retained
web/                primary Next.js operator UI
```

Module rules:

- domain imports no API/provider/UI modules;
- agents depend on typed contracts, not database/provider SDKs;
- provider SDKs are contained in adapters;
- authorization and workspace context are application-service concerns;
- UI transports cannot bypass commands/services;
- workers re-load current policy/authority at execution time;
- cross-module reads/writes use explicit interfaces and versioned payloads.

A workflow engine or broker is considered only with measured need. PostgreSQL jobs and
outbox/inbox remain the default reference implementation.

## 7. Deployment profiles

### 7.1 Community development (`IMPLEMENTED` baseline)

Local web/API, PostgreSQL, fake provider, optional local/free model, inline job drain
for convenience. No production or availability claim.

### 7.2 Community production (`TARGET`)

Single organization/workspace; API/web, worker, and scheduler processes/containers;
TLS reverse proxy; PostgreSQL; encrypted blob storage; OS/file secrets provider;
Gmail/Sheets integrations; documented backup/upgrade/recovery.

### 7.3 Enterprise self-hosted (`TARGET`)

OIDC, RBAC, service accounts, workspace isolation/RLS, Vault/KMS-compatible secrets,
external PostgreSQL/object storage, OpenTelemetry, audit export, configurable egress,
retention and model/source policy, tested upgrades and recovery.

### 7.4 Hosted SaaS (`DEFERRED`)

The architecture preserves tenant boundaries, but production SaaS requires an
independent security/privacy/abuse/SRE/billing review and implementation.

## 8. Identity, organization, and authorization (`TARGET`)

This section is not current enforcement. The existing implementation uses a shared
local API token, fixed/first-user assumptions and a single `user_account.role`; it does
not yet seed or authorize through the hierarchy below.

Core hierarchy:

```text
installation
  └── organization
        ├── workspace
        │     ├── memberships / roles
        │     ├── contacts, companies, roles, campaigns
        │     ├── identities, claims, research, drafts, messages
        │     └── policy, keys, integrations, audit
        └── organization-level identity/configuration
```

Self-hosted default creates one organization/workspace but uses the same scoped code
path. `user_account.role` is replaced by workspace membership and permissions.

Authentication profiles:

- local bootstrap admin/high-entropy token for localhost/community transition;
- OIDC Authorization Code + PKCE for enterprise;
- scoped, hashed, expiring service-account credentials;
- break-glass recovery with audit and rotation.

Authorization is capability-based and server-side. Roles provide defaults:
installation admin, workspace owner/admin, operator, reviewer, auditor, and service
account. Sensitive actions can require step-up or dual control.

All tenant records, jobs, operations, blobs, idempotency keys, caches, and audits carry
non-null `workspace_id`. Repositories require scoped context; PostgreSQL RLS provides
defense in depth in the enterprise profile.

## 9. Recruiter and source intake

The Recruiter Directory is the primary contact surface. Intake modes:

1. single manual recruiter form;
2. paste grid with mapping/preview;
3. CSV/XLSX import;
4. connected Google Sheets document/tab.

Canonical fields:

```text
name, email, company, recruiter_title, source/provenance,
region/timezone, company_url, target_role, job_url/description,
notes, do_not_contact, research policy
```

`recruiter_title` is never the candidate's `target_role`. Sheet serial numbers are
source-row references, not business identifiers. Every intake path uses the same
normalization, validation, deduplication, suppression, jurisdiction, provenance, and
quarantine services.

Sheets is not operational truth. Direction matrices declare sheet-owned,
platform-owned, revalidation, and do-not-contact fields. Conflicts are quarantined and
audited.

## 10. Company resolution and research (`TARGET`)

Company identity must be confirmed before company-specific drafting. A deterministic
resolver normalizes name/domain/official URL and exposes ambiguous resolution for
review.

Research flow:

```text
company/role source policy
  -> restricted HTTPS fetch
  -> immutable sanitized snapshot + hash
  -> agent extraction proposal
  -> schema/scope/freshness checks
  -> approved atomic research facts
  -> company/role match proposal
```

The fetcher validates DNS/IP/redirects, blocks private/link-local/metadata destinations,
enforces host/content/size/time/rate policy, executes no scripts, and has no Gmail or
broad database credential. Models never browse directly.

Research is cached per company/target-role/source version, not repeated per recruiter.
Facts carry quotes, source, observed time, validity, confidence class, verification,
and hash. Stale/unresolved research produces generic output or review, never invented
specificity.

## 11. Grounded agent architecture (`TARGET`)

Detailed contract: [AGENT_SAFETY.md](AGENT_SAFETY.md).

Narrow agents:

| Agent | Input | Output | Forbidden authority |
|---|---|---|---|
| Research extraction | sanitized snapshots | atomic fact proposals with quotes | network, activation, send |
| Matching | envelope + active evidence | evidence-id relevance plan | creating facts/claims |
| Message planning | scoped evidence ids + voice/policy | typed content plan | recipient/sender/fact mutation |
| Realization | validated plan + approved renderings | typed sentence proposal | new factual tokens in strict mode |
| Advisory QA | draft + evidence ledger | warnings | overriding hard gates |
| Reply classification | matched inbound excerpt | category/confidence | sending replies or resuming automation |

The Grounded Message Compiler validates the plan, renders facts from approved evidence,
persists a typed sentence ledger, and rejects unsupported, stale, incompatible,
cross-contact, cross-company, or cross-workspace propositions.

A model can hallucinate internally. The platform's claim is that unsupported factual
output cannot become send-eligible under strict mode. Source truth remains reviewable,
not infallible.

## 12. Human-quality writing

A versioned, owner-approved voice profile controls formality, vocabulary, sentence
length, sign-off, allowed asks, forbidden phrases, and approved examples. Voice
variation changes rhythm and structure, not facts.

Default message shape:

1. correct system-bound greeting;
2. one evidence-backed company/role reason;
3. one verified candidate capability;
4. one low-friction request;
5. human sign-off and exact reviewed resume choice.

Target 80–130 words. Evaluate human edit distance, cliché/repetition density, reviewer
approval/correction, evidence traceability, replies, bounces and opt-outs. AI-content
detectors are not release gates.

## 13. Review and operation UX (`TARGET`)

Primary navigation:

```text
Recruiters | Companies | Roles | Research | Drafts | Campaigns |
Replies | Sheets | Operations | Settings
```

Per-recipient operation:

```text
QUEUED -> VALIDATING -> RESOLVING_COMPANY -> RESEARCHING -> MATCHING
       -> PLANNING -> COMPILING -> QA -> READY_FOR_REVIEW
```

Actions:

- `Prepare outreach`: enqueue the complete prerequisite pipeline;
- `Request draft`: plan/compile when prerequisites are ready;
- `Save new revision`: persist edit and re-run compiler/QA;
- `Approve & queue`: bind the exact revision and create a send command;
- `Send now`: scheduling preference only; still queued and gated;
- `Pause`, `Reject`, `Do not contact`, `View timeline`.

Every action returns an operation id. Reload/retry does not duplicate work. Bulk
operations require explicit selection, exact count, estimated volume/cost/duration,
and policy preview.

Review shows envelope, changed fields, target role, evidence with source quotes and
freshness, sentence ledger, candidate claims, policy decisions, style/similarity,
resume mode/hash, send window, follow-up policy, and audit timeline.

## 14. Draft, approval, and send command

Edits never mutate approved drafts. Each draft revision contains canonical subject/body,
sentence ledger, evidence references, envelope, model/prompt/compiler/template/voice
versions, QA, and content hash.

Approval binds:

```text
workspace + draft revision + subject/body + sender/recipient
+ ordered attachment/link hashes + envelope hash + evidence-set hash
+ target role/profile versions + policy bundle + compiler/template/voice versions
+ compliance footer + approval actor/expiry
```

`Approve & queue` commits approval and idempotent command; it does not call Gmail.
The worker's transactional gate locks the outreach and replays all current safety
checks before recording a unique attempt/outbox event. Provider submission follows
commit. Accepted/rejected/retryable/unknown outcomes follow explicit state machines.

## 15. Resume and attachment delivery

Modes are explicit and hash-bound:

- approved PDF attachment: validated type/magic/size, scanned, encrypted storage,
  approved version, provider bytes/MIME, final hash check;
- exact allowlisted resume URL with reviewed sharing/availability state.

The platform cannot advertise attachment mode until the provider contract and MIME
path actually transmit the reviewed file. Follow-ups do not attach the resume again by
default.

## 16. Follow-up and inbound behavior

Initial profile: one follow-up by default; two only after both stages are implemented
and tested. The conservative policy requires review of every follow-up draft.

Recurring inbox polling is automatically bootstrapped, cursor-backed, idempotent and
observable. Matching precedence: message headers, provider thread id, then conservative
heuristic. A matched human reply cancels pending follow-ups before classification.
Unsubscribe/hard bounce suppress; OOO pauses; ambiguous matches require review.

Follow-up send repeats the same approval, envelope, policy, suppression, reply, rate,
and safety gates. No free-running autoresponder is in scope.

## 17. Policy-as-code

Eligibility and send decisions are versioned records, not booleans. A policy bundle
covers:

- provenance, validation, company/role resolution and jurisdiction;
- evidence verification/freshness and strict compiler status;
- suppression, replies, cooldown and prior outreach;
- identity health, quotas and sending windows;
- attachment/link/compliance/footer requirements;
- source/model/provider eligibility and budgets;
- human approval policy and batch limits;
- retention, export, and safety controls.

Each decision records ruleset/policy version, input hash, allow/deny/warn, reasons and
timestamp. Policy changes invalidate affected snapshots/approvals according to rule.

## 18. Data architecture

Detailed model: [DATA_MODEL.md](DATA_MODEL.md).

Domains:

1. organization, workspace, membership, role/permission, service account;
2. candidate profile, claims, resumes, voice profiles;
3. contacts, companies, target roles, provenance, suppression;
4. research sources, snapshots, facts, runs, match proposals;
5. campaigns, immutable batches, outreach and follow-up schedules;
6. message plans, sentence ledger, draft revisions, approvals;
7. send attempts, outbox/inbox, provider and delivery events;
8. integrations, Sheets mappings/cursors/conflicts;
9. jobs, operations, DLQ, scheduler/worker heartbeat;
10. policy bundles/decisions, agent runs/evaluations, audit;
11. retention, export/deletion and recovery runs.

Use UUID/ULID-style opaque ids, `timestamptz`, explicit state enums/checks, workspace
scoping, optimistic versions, append-only immutable records where required, and
content hashes for reproducibility. PII fields are encrypted; deterministic lookups use
separate keyed hashes.

## 19. Security architecture

See [THREAT_MODEL.md](THREAT_MODEL.md).

Enterprise targets:

- OIDC/PKCE, secure sessions, CSRF, capability-based RBAC, scoped service accounts;
- non-null workspace context and PostgreSQL RLS defense in depth;
- secrets-provider abstraction and per-workspace envelope encryption/key rotation;
- least-privilege process/database/provider credentials and egress controls;
- strict CSP/escaping/sanitization, upload/CSV protections, SSRF-safe fetcher;
- append-only audit and sensitive-content access audit;
- dependency/secret/SAST/container scans, SBOM, signed release provenance;
- documented vulnerability disclosure and supported versions.

Current local API token/keyring/Fernet design is a community baseline, not the
enterprise security model.

## 20. Reliability and operations

See [OPERATIONS.md](OPERATIONS.md).

Process roles expose liveness/readiness/startup and authenticated deep health. Queue,
scheduler, inbound poller, providers, research, model, backups and migrations emit
OpenTelemetry-compatible traces, metrics and redacted logs.

Reference objectives include send-job lag, inbound/scheduler freshness, reply
cancellation, reconciliation age, queue/DLQ health, grounding regressions and tested
RPO/RTO. Self-hosted operators configure objectives; the project provides signals,
dashboards and runbooks, not a hosted SLA.

## 21. API and compatibility contract (`TARGET`)

- versioned `/api/v1` resource/command contracts and OpenAPI;
- consistent error format with stable machine code, correlation id and safe detail;
- cursor pagination/filter/sort and bounded exports;
- `Idempotency-Key` for commands;
- optimistic concurrency (`version`/ETag) for mutable resources;
- asynchronous operation resources for long work;
- workspace/authorization context derived from identity, never trusted from arbitrary
  body fields;
- payload and job schema versions;
- deprecation window and semantic-version compatibility policy;
- migration/upgrade tests from supported prior releases.

Provider/model/secret/storage adapters declare capability and contract versions.
Third-party extensions are not trusted in-process by default; isolation/signing policy
is required before a plugin marketplace claim.

## 22. Open-source product requirements

Before public open-source release:

- owner selects and publishes a root LICENSE (`BLOCKED` decision);
- README accurately distinguishes implemented/target/deferred features;
- CONTRIBUTING, SECURITY, SUPPORT, governance and code-of-conduct policies exist;
- supported versions and vulnerability channel are published;
- deterministic bootstrap, container build and upgrade path are documented;
- CI runs unit, DB integration, failure, security, migration and agent-regression gates;
- dependencies are locked/scanned and releases include SBOM/checksums/provenance;
- issue templates separate bugs, security, provider compatibility and architecture
  proposals;
- compatibility/deprecation and contributor DCO/CLA choice are explicit.

Source visibility without a license is not open source.

## 23. Scale and capacity

The product is not limited to 2,000 contacts. Limits are installation/workspace/identity
policies. Work is chunked and restartable; research is cached per company/role; model
and fetch concurrency are bounded; sends follow reputation-safe caps.

At 20 initial messages/day, 2,000 recipients require roughly 100 sending days before
weekends/pauses; follow-ups add volume. Enterprise architecture does not justify spam.
It provides selection, batching, policy, visibility and safety for larger datasets.

Campaigns snapshot explicit selected contacts. Creating a campaign never silently
includes every contact.

## 24. Observability, audit, and privacy

Operational telemetry excludes body/prompt/source/resume/credentials by default. Audit
records actor, workspace, action, entity, correlation, policy/version/hash references,
and timestamp. Sensitive content access/export is separately authorized and audited.

Retention is configurable by data class. Suppression may survive contact deletion.
Unrelated inbox mail is not stored. Model/provider data processing, retention and region
are visible configuration and policy inputs.

## 25. Failure behavior

| Failure | Safe behavior |
|---|---|
| model unavailable/invalid | deterministic generic draft or review; no invented facts |
| stale/missing evidence | re-research, generic draft or `NEEDS_EVIDENCE` |
| ambiguous company/recipient/reply | quarantine/pause for review |
| provider timeout | `OUTCOME_UNKNOWN`, reconcile, no blind retry |
| reply/follow-up race | reply state/cancel wins at gate |
| attachment scan/read/hash failure | block send |
| sheet conflict | quarantine; DB remains authoritative |
| worker crash/redelivery | lease + handler idempotency + unique side effects |
| restore/migration uncertainty | global halt and reconciliation |
| model budget/provider policy breach | stop calls; deterministic fallback |
| tenant/workspace context missing | deny and alert |
| telemetry exporter outage | bounded buffering/drop policy; sending policy configurable |

## 26. Enterprise acceptance gates

Architecture is release-ready only when the relevant gates in
[ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md) and
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) pass. Critical gates include:

1. complete strict sentence grounding and adversarial corpus;
2. exact recipient/company/role/envelope isolation;
3. reviewed attachment/link delivery;
4. recurring scheduler/inbound recovery and real reply cancellation;
5. explicit selected batches and asynchronous preparation;
6. OIDC/RBAC/workspace isolation for enterprise profile;
7. secret/key rotation, backup/restore and migration evidence;
8. OpenTelemetry/runbooks and release supply-chain artifacts;
9. accurate status/non-claims and an approved open-source license.

## 27. Key ADRs

Existing ADRs 001–018 preserve the implemented safety baseline. Enterprise target
ADRs add:

- ADR-019: self-hosted-first, SaaS-ready product boundary;
- ADR-020: organization/workspace data isolation;
- ADR-021: strict Grounded Message Compiler;
- ADR-022: enterprise identity and authorization;
- ADR-023: secrets, envelope encryption and rotation;
- ADR-024: production process and observability contract.

Where an older ADR conflicts with an accepted newer ADR, the newer ADR governs and the
older file is marked amended/superseded.

## 28. Final position

Retain the modular monolith, PostgreSQL transaction/job foundation, provider adapters,
immutable approval, suppression, reconciliation and human review. Do not add
microservices, autonomous browser tools, or multi-tenant hosting claims prematurely.

Build enterprise trust through explicit boundaries and evidence:

> verified intake -> workspace-scoped recipient envelope -> controlled research ->
> active evidence -> grounded compiler -> sentence ledger -> human approval ->
> idempotent transactional send -> observable reply-aware recovery.

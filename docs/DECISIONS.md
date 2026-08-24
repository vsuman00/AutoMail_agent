# Product and Architecture Decisions

**Version:** 4.0 enterprise target

**Status rule:** `Locked target` authorizes architecture/implementation work but does
not mean implemented. Implementation truth is in
[ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md). Architectural rationale belongs
in ADRs; changing a locked decision requires an ADR amendment/supersession.

## Implementation snapshot (first code tranche, migration `c3d4e5f6a7b8`)

The following locked decisions now have a working baseline in the repository —
the decision text still governs, and each remains incomplete until its plan
gate passes:

- **D26 Ownership boundary** — organization/workspace/principal/membership/RBAC
  tables exist and are seeded; tenant-owned tables carry backfilled
  `workspace_id`. NOT NULL enforcement and full command-path scoping remain.
- **D32 API** — durable `operation` resources with stable error codes,
  idempotency keys and a workspace-scoped `/api/v1/operations` surface exist;
  versioning/compatibility policy remains open.
- **D4 Queue/outbox** — the PostgreSQL runner gained lease renewal, expired-lease
  reclaim, graceful shutdown, worker heartbeats and durable recurring-beat
  bootstrap/materialization with no-burst catch-up.
- **D15 Sending limits / Phase-3 batches** — campaigns can only send through
  explicit, sealed recipient batches (`campaign_batch`); implicit select-all is
  structurally rejected at the service boundary.

## Locked decisions

| # | Decision | Locked value | Rationale / ADR |
|---|---|---|---|
| D1 | Product boundary | Open-source self-hosted first; SaaS-ready boundaries; hosted SaaS deferred | ADR-019 |
| D2 | Backend | Python 3.12+ and FastAPI modular monolith | ADR-001/012 |
| D3 | Primary data store | PostgreSQL 16 reference; external/managed Postgres allowed in enterprise profile | Transactional integrity and portability |
| D4 | Queue/outbox | PostgreSQL jobs/outbox/inbox until measured evidence justifies extraction | ADR-006/024 |
| D5 | Reference email provider | Gmail API through a versioned provider capability contract | ADR-008/011 |
| D6 | Inbound default | Cursor-based polling; no required public webhook | Self-hosting and attack-surface reduction |
| D7 | Delivery semantics | Provider acceptance, DSN and inferred delivery are distinct; no false delivery guarantee | ADR-011 |
| D8 | Model access | Governed, pluggable gateway; deterministic/no-LLM path remains functional | ADR-018/021 |
| D9 | Cost | $0-capable community profile; enterprise infrastructure/providers are operator choices | ADR-017/019 |
| D10 | Approval | Exact immutable draft-revision approval; every initial and pilot follow-up requires human approval | ADR-004/021 |
| D11 | Follow-ups | One default; advertise two only after both stages and races are implemented/tested | Recipient safety |
| D12 | Tracking | No open pixels/click tracking by default | Privacy and deliverability |
| D13 | Resume delivery | Exact approved PDF attachment or exact allowlisted link; reviewed mode/hash cannot change | Approval integrity |
| D14 | Research | Controlled public company/job research through restricted fetcher; no direct model browse/private-person enrichment | ADR-021; THREAT_MODEL |
| D15 | Sending limits | Layered installation/workspace/identity/campaign/domain limits; conservative defaults and audited expansion | Abuse/reputation protection |
| D16 | External source authority | Database is operational truth; Sheets/files/manual/paste are intake/export surfaces | ADR-002 |
| D17 | Sheet changes | Direction matrix; email edits revalidate; DNC applies suppression; conflicts quarantine | Race/data integrity |
| D18 | OOO behavior | Pause/defer and route to review | Recipient experience |
| D19 | Ambiguous reply/company/identity | Pause/quarantine; default deny | Safety |
| D20 | Unsubscribe | Reply keyword + supported List-Unsubscribe behavior; no claim of HTTPS one-click until implemented | Provider/deployment reality |
| D21 | Jurisdiction | Versioned default-deny policy; operator/legal owner configures allowed regions/basis | Not legal advice |
| D22 | Email validation | Syntax, Unicode/IDNA, disposable policy and MX; no SMTP probing by default | Privacy/reliability |
| D23 | Environments | dev fake-only; staging allowlisted; production sending disabled until readiness gate | Environment isolation |
| D24 | Grounding | Strict Grounded Message Compiler is the only send-enabled agent mode | ADR-021 |
| D25 | Recruiter intake | Manual, paste grid, CSV/XLSX and Sheets use one validation/provenance pipeline | Consistency |
| D26 | Ownership boundary | Organization + workspace + principal/membership; non-null workspace scope on owned data | ADR-020 |
| D27 | Enterprise identity | OIDC/PKCE human auth, capability RBAC, scoped service accounts; local token is community-only | ADR-022 |
| D28 | Secret custody | Secrets-provider abstraction, per-workspace envelope encryption and rotation target | ADR-023 |
| D29 | Production topology | Separate web, worker, scheduler/migration roles; no inline production jobs | ADR-024 |
| D30 | Primary UI | Next.js is canonical operator UI; Jinja/HTMX is local/legacy until maintained or deprecated explicitly | ADR-012 |
| D31 | Telemetry | OpenTelemetry-compatible traces/metrics/logs with PII-safe schema; audit is separate | ADR-024 |
| D32 | API | Versioned REST/OpenAPI, async operation resources, idempotency, pagination, stable errors and compatibility policy | Enterprise supportability |
| D33 | Extensions | In-tree/trusted adapters first; capabilities and contract versions required; no arbitrary untrusted in-process plugins | Supply-chain boundary |
| D34 | Release claims | Capability status and gates govern marketing; no absolute AI/compliance/HA claims | Credibility |
| D35 | Hosted SaaS | Separate future decision requiring isolation, privacy, abuse, billing and SRE proof | ADR-019 |

## Open/blocking decisions

| # | Decision | Required before | Recommended default |
|---|---|---|---|
| O1 | Initial jurisdiction policy and legal basis | any real production outreach | empty/default deny; obtain appropriate legal advice |
| O2 | Sender postal/contact disclosure | production campaign approval | owner-supplied valid disclosure |
| O3 | Contact/research/message/audit retention by data class | enterprise release | documented configurable policy; suppression exception |
| O4 | Raw inbound excerpt retention | production inbound review | minimum encrypted excerpt, short retention |
| O5 | Resume formats | attachment implementation | PDF only initially |
| O6 | Model daily/workspace budget | model-enabled production | hard configurable reservation; deterministic fallback |
| O7 | Research source/robots/terms policy | automated research | official company and owner-supplied job pages only |
| O8 | Follow-up approval after measured pilot | any approval automation | individual approval remains default |
| O9 | Open-source license | public open-source release | owner/legal choice; Apache-2.0 is enterprise-friendly but not selected here |
| O10 | Contributor attestation | first external contribution | choose DCO or CLA; prefer DCO unless project needs assignment |
| O11 | Supported OS/container/database/browser matrix | first supported public release | Linux/Docker + PostgreSQL 16; macOS dev; publish exact versions |
| O12 | Release support window | first stable release | current minor + security-supported prior minor, subject to capacity |
| O13 | Enterprise IdP compatibility set | enterprise preview | standards-compliant OIDC first; SAML/SCIM deferred |
| O14 | Default RPO/RTO and backup target | production profile | community 24h/4h reference; operator configurable and tested |
| O15 | Jinja/HTMX future | stable UI release | operations fallback with explicit parity subset, or deprecate |
| O16 | License/dependency policy for model/provider adapters | third-party adapter ecosystem | permissive compatible licenses and reviewed in-tree adapters first |

## Decision enforcement

1. A target decision requires implementation tasks and acceptance evidence.
2. An implementation that contradicts a locked decision must update/supersede the ADR
   in the same change; silent drift is not accepted.
3. Security, tenant, grounded-agent, migration, provider and release-boundary changes
   require architecture review.
4. Model/prompt/policy/source changes are versioned releases even without code changes.
5. Open decisions retain safe defaults; unresolved blockers cannot be bypassed through
   configuration or UI wording.

# Production Operations and Reliability

**Status:** Normative target for future supported self-hosted releases

**Scope:** community production and enterprise self-hosted profiles

> This is not evidence that a currently supported production release exists. Current
> runtime/telemetry/backup capabilities and missing gates are listed in
> [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md).

## 1. Operating principles

- Sending is a safety-critical side effect, not a best-effort web request.
- The database is the durable source of truth; queues and provider outcomes reconcile.
- Every process can restart without duplicate sending or lost suppression/reply state.
- Unknown provider outcomes stop and reconcile; they are never blindly retried.
- Backpressure and small batches are preferred to bursts.
- Restore, migration, or severe health uncertainty starts/keeps sending halted.
- Operators need actionable state, not only logs.

## 2. Runtime topology

Reference production topology:

```text
Reverse proxy / TLS
        |
  Web UI + API (N replicas where supported)
        |
     PostgreSQL 16 -------- object/blob storage
        |
  Worker pool (queue allowlists and concurrency)
        |
  Scheduler/beat leader
        |
  Gmail / Sheets / LLM / research fetcher
```

The modular monolith is packaged into distinct process roles:

- `web`: UI and versioned control-plane API; no long-running model/research work;
- `worker`: queue handlers with explicit queue and concurrency configuration;
- `scheduler`: recurring-job materialization and health lease;
- `research-fetcher` (`TARGET`): restricted egress/content retrieval boundary;
- `migration`: one-shot, mutually exclusive schema operation.

Dev inline execution is not a production mode.

## 3. Queue and scheduler contract

Every job has:

```text
workspace_id, queue, payload_schema_version, idempotency_key, correlation_id,
priority, run_at, visible_at, lease_owner, lease_expires_at, attempts,
max_attempts, status, last_error_code, created_at
```

Requirements:

- atomic claim with `FOR UPDATE SKIP LOCKED`;
- lease renewal for work longer than the base lease;
- handler-level idempotency, not only queue deduplication;
- exponential backoff with jitter and provider `Retry-After` support;
- permanent/transient/unknown error taxonomy;
- poison-message quarantine/DLQ with safe replay through current policy;
- per-workspace fairness and concurrency limits before multi-workspace support;
- queue payload schema versioning and migration/compatibility policy;
- graceful shutdown that stops claims, completes/abandons leases safely, and reports
  readiness false;
- recurring scheduler and inbound jobs bootstrapped automatically and repaired when
  missing, without creating duplicates.

PostgreSQL remains the default queue. Extraction to a workflow engine or broker needs
measured evidence: unacceptable lock contention, throughput, scheduling semantics,
or operational isolation—not fashion.

## 4. Health endpoints

| Endpoint | Meaning |
|---|---|
| Liveness | process event loop is alive; no dependency check |
| Readiness | required configuration loaded, DB reachable, migrations compatible, process role ready |
| Startup | initialization/migration compatibility completed |
| Deep/operator health | provider auth, queue lag, scheduler/inbound freshness, storage, backups; authenticated only |

A process must not be ready when it cannot safely execute its role. Provider outage
can degrade readiness selectively; it must not expose secrets or PII in health output.

## 5. Service-level indicators and objectives

Self-hosted operators own infrastructure availability. The reference distribution
supplies measurable objectives rather than promising a hosted SLA.

| SLI | Initial reference objective |
|---|---|
| Control-plane successful request ratio | 99.9% over 30 days, excluding planned maintenance/operator dependency failure |
| API latency | p95 < 500 ms for non-export/non-preparation commands |
| Visible send-job lag within an allowed window | p95 < 5 minutes |
| Inbound-poll freshness | p95 < 5 minutes; page at 15 minutes in active sending periods |
| Scheduler-heartbeat age | < 2 intervals; page when stale |
| Detected-reply to follow-up cancellation | p95 < 2 minutes after ingestion |
| Unknown provider outcomes unreconciled | page at 15 minutes; critical by policy threshold |
| DLQ age | no unacknowledged P0/P1 item beyond policy target |
| Backup success | daily according to profile |
| Restore objective | community default RPO 24h / RTO 4h; enterprise configurable and tested |
| Strict-grounding safety regressions | zero accepted in release corpus |

SLOs are configurable and must match actual topology. Do not label a self-hosted
installation noncompliant merely because a reference SLO was intentionally changed;
show the configured objective and measured result.

## 6. Telemetry

Adopt OpenTelemetry-compatible traces, metrics, and structured logs.

### Tracing

Propagate `trace_id`, `request_id`, `correlation_id`, `workspace_id` (non-PII internal
id), campaign/outreach/job ids, and provider request id across API, job, model,
research, and provider calls. Do not put email, body, prompt, source text, token, or
resume content in spans.

### Metrics

- request rate/error/latency by route template;
- queue depth, ready age, claim rate, duration, retry, lease expiry, DLQ;
- scheduler/inbound heartbeat and cursor age;
- send gates by decision reason;
- provider outcomes, rate limits, reconciliation age, bounce/reply/suppression;
- research fetch/extract/cache/freshness and blocked-source decisions;
- model calls, latency, tokens/cost, schema failure, fallback, safety rejection;
- draft review/edit/approval and evidence/style quality aggregates;
- backup/restore and migration status.

Avoid high-cardinality labels such as email, full ids where unnecessary, URLs, model
outputs, or error strings.

### Logging

JSON logs include timestamp, severity, service role/version, event name, ids, stable
error code, and redacted metadata. Central redaction tests cover emails, phone numbers,
postal addresses, OAuth/API keys, resume/body/prompt text, source quotes, and database
URLs.

## 7. Alerts and runbooks

Every paging alert has severity, owner, user impact, dashboard/query, first actions,
mitigation, escalation, and resolution criteria.

Minimum runbooks:

- global/workspace halt and safe resume;
- Gmail/Sheets auth failure and token revocation;
- provider rate limit/outage;
- unknown send reconciliation;
- inbound cursor expiry and poll staleness;
- queue backlog, stuck leases, and DLQ replay;
- scheduler heartbeat loss;
- wrong-recipient/duplicate/unsupported-claim incident;
- research source compromise/SSRF signal;
- key/credential rotation and compromise;
- backup failure, restore, and post-restore reconciliation;
- failed/partial migration and rollback/forward-fix;
- model/prompt/policy rollback;
- storage capacity and database degradation.

## 8. Backup and disaster recovery

Back up:

- PostgreSQL data and migration version;
- encrypted resume/research/blob objects and manifests;
- policy/prompt/template/compiler/voice versions needed to interpret approvals;
- deployment configuration without secret values;
- key references/rotation metadata (not plaintext KEKs in the same backup).

Requirements:

- encrypted, access-controlled, integrity-checked archives;
- retention and off-host copy according to profile;
- restore into an isolated environment;
- application version and schema compatibility validation;
- global sending halt after restore;
- reconciliation of provider outcomes, inbox/sheet cursors, scheduler jobs, leases,
  object references, and safety controls;
- operator confirmation before resume;
- periodic automated and human-observed restore drills.

Backup success without restore evidence is not a recovery capability.

## 9. Database changes and upgrades

- semantic versioning for supported releases;
- explicit supported upgrade paths; no arbitrary version jumps;
- preflight checks for PostgreSQL/application versions, disk, backup, and active jobs;
- migration advisory lock and one migration actor;
- expand/migrate/contract for changes requiring compatibility across process replicas;
- no destructive contraction in the same release that introduces a replacement;
- data backfills resumable, observable, workspace-scoped, and rate-limited;
- downgrade is not assumed; provide rollback when safe or forward-fix/restore plan;
- release candidate tests upgrade real prior-version fixtures and verify audit/hash
  interpretation.

## 10. Capacity and backpressure

Operators configure limits per installation/workspace/identity/provider:

- contacts/import and file bytes;
- active campaign/batch size;
- research fetch and model concurrency;
- queue workers and per-queue concurrency;
- daily/hourly/domain send caps;
- model token/cost budgets;
- API rate, export size, and retention jobs;
- database/object-storage thresholds.

Preparing thousands of contacts creates bounded jobs and company-level research cache;
it never owns one HTTP request. The UI exposes selected count, estimated duration,
cost, send volume, and limiting policy before start.

## 11. Deployment hardening

Reference container profile target:

- pinned image digests; non-root user;
- read-only root filesystem and dedicated writable volumes where practical;
- health probes and graceful termination;
- explicit CPU/memory limits;
- TLS at trusted proxy and secure forwarded-header policy;
- database TLS for remote DB;
- secrets mounted through a provider/file, not baked into image;
- egress policy separating web, worker, research, and provider needs;
- no development reload, inline workers, debug endpoints, or default credentials;
- migration job runs before rolling process promotion;
- artifacts, images, checksums, SBOM, and provenance published/signed per release.

Kubernetes manifests/operators are deferred until the container contract is stable and
support ownership exists.

## 12. Release and rollback

Release candidate sequence:

1. build from reviewed tag;
2. quality, integration, failure, migration, security, and agent-evaluation suites;
3. dependency/license/secret/SAST/container scans and SBOM;
4. upgrade and restore drill from supported previous release;
5. fake-provider and allowlisted live-provider canary;
6. signed artifacts and release notes with capability status/limitations;
7. staged deployment with sending halted where risk requires;
8. health/reconciliation checks, then controlled resume;
9. rollback/forward-fix decision using documented compatibility.

A model/prompt/policy change follows release governance even when application code is
unchanged.

## 13. Supportability

A support bundle command (`TARGET`) should collect:

- application/deployment versions and capability flags;
- migration revision;
- redacted configuration provenance;
- queue/heartbeat/health summaries;
- provider connection state without tokens;
- recent stable error codes and correlation ids;
- telemetry exporter health;
- backup status;
- prompt/model/policy/compiler versions.

It must exclude PII, bodies, prompts, source text, credentials, and decrypted resumes by
default. Sensitive additions require explicit operator selection and warning.

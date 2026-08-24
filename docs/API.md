# API and Asynchronous Operation Contract

**Status:** Target contract; current `/api/v1` is partial

**Audience:** frontend, CLI, integration and provider developers

> Requirements below are not uniformly enforced today. The legacy Jinja campaign
> compatibility path remains synchronous; the canonical Next.js `/api/v1` campaign
> preparation path returns a durable operation and queues bounded preparation work.
> IMPLEMENTATION_PLAN Phase 3 introduces operation resources, explicit selected
> batches, idempotency, pagination and compatibility tests before this contract can be
> treated as supported.

## Principles

- REST transport maps to application commands/queries; it does not contain business
  shortcuts.
- Identity supplies principal/workspace context; arbitrary body scope is ignored.
- Long work returns an operation resource, never owns an HTTP request.
- Mutating commands are idempotent and optimistically concurrent.
- Errors are stable machine contracts without secret/PII leakage.

## Versioning

- Base path `/api/v1` for public supported REST resources.
- OpenAPI document is versioned/snapshotted in release CI.
- Backward-compatible fields/endpoints may be added within a major version.
- Removing/renaming/reinterpreting fields, states or errors requires a new major or a
  documented deprecation/migration window.
- Job payload, provider SPI, agent schema, policy and event versions are independent of
  REST version and recorded explicitly.
- Stable releases publish supported client/server compatibility.

## Requests

- `Authorization`/secure session identifies principal; workspace is authorized context.
- `X-Request-ID` accepted/returned when valid, otherwise generated.
- `Idempotency-Key` required for side-effect commands; uniqueness includes workspace,
  command type and canonical request hash.
- `If-Match`/version required for mutable resources where lost updates matter.
- Request/body/file limits are endpoint- and profile-specific.

## Responses

Use explicit resource DTOs; never serialize ORM objects directly. Times are RFC3339
UTC; ids are opaque strings; enums are stable machine values.

Errors follow a consistent structure, e.g.:

```json
{
  "type": "https://automail.example/problems/policy-denied",
  "title": "Command denied by policy",
  "status": 409,
  "code": "POLICY_DENIED",
  "request_id": "...",
  "correlation_id": "...",
  "reasons": ["SUPPRESSED"],
  "detail": "Safe operator-facing detail"
}
```

Stack traces, SQL, provider payloads, tokens, email/body/resume/source text are never
returned.

## Pagination/filtering

All potentially unbounded collections use cursor pagination with a hard maximum.
Filtering/sorting fields are allowlisted and indexed. Audit/timeline queries filter in
SQL, not by loading all rows. Exports are bounded async operations with authorization,
retention and audit.

## Asynchronous operations

Commands such as import, prepare outreach, research, draft generation, bulk validation,
sync, export, retention, replay, backup/restore and key rotation return `202` plus:

```json
{
  "operation_id": "...",
  "state": "QUEUED",
  "status_url": "/api/v1/operations/..."
}
```

States: `QUEUED`, `RUNNING`, `WAITING_REVIEW`, `SUCCEEDED`, `FAILED`, `CANCELLED`.
Steps/progress use stable values/counts; errors use stable codes. Retrying the same
idempotency key returns the same compatible operation/result.

Campaign preparation creates one `campaign.prepare` operation for one sealed batch,
then enqueues one `campaign_prepare` job per eligible outreach. The operation detail
contains the campaign and batch identifiers, and progress counts only committed
`READY_FOR_REVIEW` rows. `POST /api/v1/operations/{id}/cancel` is cooperative;
`POST /api/v1/operations/{id}/retry` creates an idempotent retry for unresolved
outreaches after a failed preparation.

Cancellation is cooperative and cannot undo external effects. A send already submitted
transitions through provider outcome/reconciliation, not fake cancellation.

## Command examples

- create/update/import recruiter;
- prepare selected batch;
- request draft for one envelope;
- save draft revision;
- approve and queue exact revision;
- halt/resume allowed scope;
- resolve conflict/review item;
- replay DLQ through current authorization/policy.

`Send now` means `run_at=now` on an approved queued command; it never calls Gmail from
the request.

## Authorization and audit

Every command/query declares required capability. Object-level workspace ownership is
verified at service/repository boundary. Sensitive reads/exports are audited.
Installation-admin support access does not imply workspace-content access.

## Provider capability contract

`GET /api/v1/settings` publishes the selected email adapter's capabilities under
`provider_capabilities`. The current contract includes:

```json
{
  "provider": "fake",
  "supports_pdf_attachments": true,
  "attachment_modes": ["none", "attachment"]
}
```

`attachment` batches are rejected during campaign approval unless the selected
adapter explicitly reports `supports_pdf_attachments=true`. Capability absence is
treated as unsupported. Fake and Gmail report `true` because the reviewed PDF
storage and exact MIME delivery contracts are available; live Gmail mailbox evidence
is still a release gate.

Resume workflow:

- `POST /api/v1/resumes` with a PDF multipart upload stores encrypted bytes and returns
  an unapproved `version_id` plus its SHA-256 metadata.
- `POST /api/v1/resumes/{version_id}/approve` verifies the decrypted bytes and marks the
  immutable version reviewed.
- Attachment batches must reference that reviewed version; changed, missing or
  quarantined bytes fail the send gate.

Contact intake workflow:

- `POST /api/v1/contacts/intake` accepts `{ "source": "manual"|"paste", "rows": [...] }`.
- Rows are capped, normalized and passed through the same importer as CSV/XLSX, so
  duplicates, invalid addresses and active suppressions are reported per row.
- `paste` remains in `import_batch.source_type` and `source_reference`; the resulting
  contact uses the schema-approved `manual` source type.

## Rate and abuse controls

API rate limits are separate from email send caps. Limits apply by installation,
workspace, principal/service account, route/command and cost class. Expensive work also
checks queue/research/model budgets before accepting a command.

## Rollout from the current API

1. Inventory each `/api/v1` endpoint as baseline/partial/target.
2. Add request/principal/workspace context and stable errors without changing current
   resource meanings.
3. Introduce idempotency/optimistic concurrency on commands and operation resources for
   long work.
4. Move campaign/import/research/draft work out of requests; keep a documented
   deprecation response/path rather than silently changing semantics.
5. Add bounded pagination/server-side filtering before calling list endpoints stable.
6. Snapshot OpenAPI and announce a deprecation window before any incompatible removal.

No existing synchronous behavior is grandfathered into the supported enterprise
contract merely because it is under `/api/v1`.

## Compatibility tests

Release CI verifies:

- OpenAPI snapshot/semantic diff;
- error/state compatibility;
- idempotency and optimistic concurrency;
- pagination stability;
- old supported client fixtures;
- job/event/agent schema compatibility;
- cross-workspace authorization and PII-safe errors.

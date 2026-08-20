# AutoMail Architecture

**Version:** 2.0 (revised 2026-08-14 — incorporates full expert review: P0 critical
fixes, P1 robustness improvements, P2 refinements, and the zero-cost constraint)
**Supersedes:** the original proposal document.
**Normative companions:** [DATA_MODEL.md](DATA_MODEL.md), [DECISIONS.md](DECISIONS.md),
[IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [adr/](adr/).

---

## 1. Final design position

AutoMail is **not** "an AI agent that emails recruiters." It is:

> A policy-controlled outreach workflow system where AI assists with matching,
> drafting, and reply classification, while humans and deterministic services
> control identity, eligibility, approval, sending, suppression, and follow-up.

That separation is what makes the system auditable, recoverable, and safe to evolve.

## 2. Core invariants

1. **Send gate.** No email is sent unless, *inside one database transaction*, the
   outreach is eligible, the draft approval is valid and unexpired and bound to the
   exact content hash, rate-limit tokens are consumed, no suppression exists, no
   inbound reply exists, no safety control is set, and the campaign is running
   (ADR-013).
2. **Agents propose; services execute.** Agent outputs are schema-validated
   proposals. Only deterministic services perform side effects (ADR-003).
3. **Immutable approved drafts.** Any change to subject, body, attachments, sender,
   or recipient changes the content hash and invalidates the approval (ADR-004).
4. **Global suppression.** Unsubscribe / do-not-contact applies across all campaigns,
   forever, independent of contact deletion (ADR-005).
5. **Unknown is not retryable.** An unknown provider outcome is a reconciliation
   state, never an automatic re-submit (ADR-007).
6. **Verified claims only.** Every generated sentence describing the candidate maps
   to user-verified claims; hard-gated categories auto-reject on missing evidence
   (ADR-009, ADR-016).
7. **Database is the source of truth.** The spreadsheet is an import/export surface
   and can never silently overwrite operational state (ADR-002).
8. **Dev/staging cannot reach real recipients.** The fake provider in dev and the
   recipient allowlist in staging are hard-wired, not conventions (D23).

---

## 3. Scope

### In scope

Import (CSV/XLSX/Sheets) → normalize, validate (incl. free MX checks), deduplicate,
classify → claim-constrained drafting → QA (fake claims, fake links, injection
artifacts) → human approval → Gmail send with transactional preflight → DSN bounce
parsing + reply polling → conditional follow-ups with race-safe cancellation →
suppression → Sheets status sync → audit, metrics, DLQ, kill switches, dry runs.

### Explicitly out of scope (initial system)

Scraping/harvesting addresses · buying or auto-enriching lists · sending without
provenance · domain rotation / limit evasion · autonomous applications or
negotiation · AI changing the candidate's title/seniority without explicit user
confirmation · fake identities · **auto-replying to human recruiters** · multi-tenant
SaaS (deferred to Phase 7 with a separate security review) · public webhook endpoint
(D6) · open/click tracking (D12) · paid email-verification vendors (D22).

## 4. Design assumptions (locked)

| Area | Value |
|---|---|
| User model | One candidate, personal job hunting (D1) |
| Sending identity | One consumer `@gmail.com` mailbox, Gmail API (D5) |
| Source of truth | Platform DB; Sheets is import/export surface (D16) |
| Approval | Human approval for every draft in MVP (D10) |
| Follow-ups | 1 default, 2 max, conditional (D11) |
| AI | Optional, replaceable; deterministic template fallback always available (D8) |
| Scale | Hundreds–low thousands of contacts over time; ≤50 sends/day ceiling (D15) |
| Deployment | Single user, local machine, free components only (D9) |
| Compliance | Jurisdiction allowlist required before production (D21) |

## 5. Cost model — zero infrastructure (ADR-017)

| Need | Choice | Cost |
|---|---|---|
| Email transport | Gmail API (consumer) | $0 (~500/day Google limit; we cap at 20) |
| DNS/SPF/DKIM/DMARC | **None to manage** — Google authenticates gmail.com | $0 |
| Database / queue / scheduler | Local PostgreSQL 16 (+ job table) | $0 |
| Secrets | macOS Keychain via `keyring`; Fernet field encryption | $0 |
| File storage (resumes) | Local encrypted directory | $0 |
| Inbound events | Polling `history.list`; no tunnel/public endpoint | $0 |
| Spreadsheet | Google Sheets API (free quota) | $0 |
| Email validation | Syntax + MX (dnspython) + vendored disposable blocklist | $0 |
| Attachment scanning | ClamAV (optional, local) | $0 |
| Observability | Structured logs + built-in metrics + HTMX dashboard | $0 |
| LLM | **Gemini free tier default**; Ollama offline; paid opt-in | $0 default, hard daily cap if paid (O6) |

Custom domain + Google Workspace + Postmaster Tools reputation data is a documented
**optional paid upgrade path**, not required (ADR-011).


---

## 6. Architecture choice

**Modular monolith + separate worker processes** (ADR-001). One codebase, explicit
module boundaries, one PostgreSQL that is also the job queue (ADR-012). No workflow
engine, no Kafka, no microservices — revisit only with operational evidence.

Processes (all local, all free):

```text
automail-api      FastAPI control plane + HTMX review UI
automail-worker   job runner: import/eligibility/drafting/QA/send/inbound/sync/DLQ
automail-sched    due-action promotion, rate refill, reconciliation timers
postgres 16       data + job queue + outbox
```

## 7. System context & trust boundaries

```mermaid
flowchart LR
    U["Owner (candidate)"] --> UI["HTMX review UI"] --> API["FastAPI control plane"]
    CSV["CSV / XLSX"] --> IMP["Import service"]
    SHEET["Google Sheets"] <--> SYNC["Sheets sync"]
    IMP --> DB[("PostgreSQL")]
    SYNC <--> DB
    API --> DB
    API --> PE["Policy & eligibility engine"] --> DB
    DB --> DRAFT["Drafting agent"] --> LLM["LLM gateway\n(Gemini free / Ollama / paid opt-in)"]
    DRAFT --> QA["QA agent + deterministic gates"] --> APR["Human approval"] --> DB
    DB --> SCHED["Scheduler"] --> SEND["Send orchestrator\n(transactional preflight)"]
    SEND --> GMAIL["Gmail API"] --> RCPT["Recruiter mailbox"]
    GMAIL -->|"own mailbox only"| INB["Inbound poller\nhistory.list + DSN parser"]
    INB --> RC["Reply classifier"] --> PE
    RC --> SCHED
    DB --> AUD["Append-only audit"] 
    DB --> MET["Metrics dashboard"]
```

Trust boundaries:

1. **User input** (rows, claims, preferences) — validated, never executed.
2. **Third-party content** (recruiter text, job descriptions, inbound mail, DSNs) —
   untrusted *data*, never instructions; fetched only through the authenticated Gmail
   connection to our **own** mailbox, which is the authenticity anchor (no public
   endpoint means no webhook-forgery surface).
3. **LLM provider** — receives minimum necessary data; never credentials, never raw
   inbox; structured outputs only; budget-capped.
4. **Gmail** — transport + source of inbound truth; all responses normalized and
   validated; timeouts → reconciliation, never blind retry.
5. **Google Sheets** — external sync target; per-column authority matrix (§18).


---

## 8. Components

| Component | Owns | Must not own |
|---|---|---|
| Control-plane API + UI | commands, auth, validation, review screens, kill switches | long-running AI/email work |
| Import service | parsing, row validation, provenance, quarantine | sending decisions |
| Contact service | canonical contacts, dedup, MX/disposable validation results | drafting |
| Policy & eligibility engine | recorded `policy_decision`s, template linting, jurisdiction matrix | transport |
| Claim registry | verified facts, evidence | rewriting experience w/o confirmation |
| Drafting agent | draft proposals + claim/link references | approval, sending |
| QA pipeline | deterministic gates + QA agent warnings/rejects | final eligibility (that's policy's) |
| Approval service | human decisions, hash binding, expiry | editing approved content |
| Scheduler | due promotion, business-day math, leases | content, provider retries |
| Send orchestrator | transactional preflight, idempotency, submission | truthfulness decisions |
| Provider adapter | Gmail API, DSN normalization, threading | global policy |
| Inbound poller | history cursor, message fetch, DSN routing | auto-replies |
| Reply classifier | classification proposals | irreversible actions |
| Sheets sync | external row updates, conflict quarantine | replacing DB authority |
| Audit service | append-only history | mutable business state |
| Observability | metrics, alerts, dashboard | storing bodies unnecessarily |
| Operations assistant | health summaries, recommendations | raising limits, disabling suppression, self-approval, resume |

## 9. Agent architecture

Narrow agents only — no general-purpose "email agent." All are real LLM-backed
components (with a deterministic template fallback), never stubs that pass data
through unchecked.

### 9.1 Agents and authority

| Agent | Input | Output (schema-validated) | Explicitly cannot |
|---|---|---|---|
| Research/matching | contact, company, role text | role category, relevance, evidence refs, confidence | harvest contacts, browse web (D14), send |
| Drafting | profile, **active verified claims only**, contact/role, template version, tone/length | `subject, body, personalization_fields_used, claim_ids_used, link_urls_used, evidence_refs, confidence, warnings, model_id, prompt_version, input_hash` | invent names/facts/titles, add non-allowlist links, change sender/recipient |
| QA | draft + claims + allowlist + recruiter text | `verdict(pass/warn/reject), violations[], unsupported_spans[], injection_artifacts[], link_violations[]` | approve — verdict is advisory to policy + human |
| Reply classifier | inbound message | `class, confidence, rationale` | act irreversibly; uncertain ⇒ pause |
| Ops assistant | metrics/audit views | summaries, suggested actions | any mutation (§8) |

### 9.2 Agent contract (persisted as `agent_run`)

`request_id, entity_id, input_snapshot_hash, output_schema_version, model_id,
prompt_version, confidence, warnings, evidence_refs, tokens, cost_usd, created_at,
expires_at`. Outputs become executable only after deterministic validation and,
where required, human approval.


### 9.3 Truthfulness & forgery defenses (the "catch the fakes" layer)

Real, testable defenses — each with a deterministic check, not just a prompt plea:

| Threat | Defense | Gate |
|---|---|---|
| Hallucinated candidate fact | Draft may reference **only active verified claim ids**; claim text injected by the system, not the model | hard reject |
| Title inflation ("AI Engineer Intern"→"AI Engineer") | `title/employer/date_range/degree` are **hard-gated**: sentence lacking a claim ref ⇒ auto-reject (ADR-016) | hard reject |
| Fake/hallucinated link | every URL in draft ⊆ `candidate_profile.links_allowlist`; anything else stripped + rejected | hard reject |
| Fake recipient domain | syntax + IDNA + disposable blocklist + **DNS MX lookup** at validation (D22) | ineligible |
| Prompt injection via job text | recruiter/job content passed as delimited data fields; QA scans output for echoed instructions, unexpected URLs, identity changes | hard reject |
| Forged provider "events" | none possible: inbound arrives only via authenticated fetch of our own mailbox; payload schema-validated (D6) | n/a |
| Spoofed DSN | DSNs are parsed only from messages fetched via Gmail API; unmatched `Original-Message-ID` ⇒ quarantine for review | quarantine |
| Deceptive subject | deterministic lint: no fake `Re:`/`Fwd:` prefixes, no misleading urgency patterns | hard reject |
| Attachment mismatch | `resume_version_id` must equal the approved, scan-clean version | hard reject |

### 9.4 Fallback behavior

LLM timeout/error/budget ⇒ **deterministic template draft** (claims inserted by the
system), flagged `origin=deterministic`, queued for the same human review. The
system never invents recruiter names, company facts, job titles, or achievements.
`AUTOMAIL_LLM=off` runs the entire platform without AI (tested in CI).

---

## 10. Data model

See [DATA_MODEL.md](DATA_MODEL.md) — normative. Key points: relational everything;
encrypted PII + HMAC dedup hashes; immutable drafts/approvals/audit; `content_hash`
binding; `safety_control`, `jurisdiction_policy`, `agent_run`, `rate_limit_bucket`
tables; ten DDL-enforced uniqueness constraints that make the safety invariants
structural rather than conventional.

## 11. State machines

### 11.1 Campaign

`DRAFT → VALIDATING → AWAITING_APPROVAL → APPROVED → RUNNING → PAUSED → DRAINING →
COMPLETED`; any non-terminal → `CANCELLED` | `FAILED_REQUIRING_REVIEW`.
Entering `RUNNING` requires: healthy identity, valid provider connection, policy
snapshot frozen, suppression evaluated, batch approved, projected volume inside
warm-up caps, template version `lint_status=passed`, sender postal address set.

### 11.2 Per-recipient outreach

`IMPORTED → NORMALIZED → VALIDATED → ELIGIBLE → DRAFTING → READY_FOR_REVIEW →
APPROVED → SCHEDULED → SENDING → PROVIDER_ACCEPTED → DELIVERY_PENDING →
ASSUMED_DELIVERED → COMPLETED_NO_REPLY` (terminal success after final follow-up
window with no reply).

Branches: `VALIDATED→INVALID` · `ELIGIBLE→SUPPRESSED` ·
`READY_FOR_REVIEW→REJECTED→DRAFTING` (regeneration, **max 3 attempts** →
`FAILED_REQUIRING_REVIEW`) · `APPROVED→APPROVAL_EXPIRED→DRAFTING` ·
`APPROVED→CANCELLED` · `SENDING→PROVIDER_REJECTED` ·
`SENDING→PROVIDER_OUTCOME_UNKNOWN→(reconcile)→PROVIDER_ACCEPTED|PROVIDER_REJECTED` ·
`DELIVERY_PENDING→BOUNCED` · any active → `DO_NOT_CONTACT` (operator-irreversible
without explicit action + audit) · any active → `REPLIED` (terminal for automation;
conversation continues manually — no auto-reply, ever).

`REPLIED`, `BOUNCED`, `DO_NOT_CONTACT` stop all future follow-ups by default.

### 11.3 Follow-up

`NOT_PLANNED → PLANNED → DUE → CLAIMED → FINAL_PREFLIGHT → SENT`; cancellations:
`→CANCELLED_REPLY | CANCELLED_UNSUBSCRIBE | CANCELLED_BOUNCE | CANCELLED_COMPLAINT |
CANCELLED_MANUAL | CANCELLED_POLICY`. Final preflight re-checks reply/DSN/
suppression/safety **inside the send-gate transaction**.

### 11.4 Reply/follow-up race protocol

1. Inbound poller records the message and marks outreach `REPLIED` **in one tx**.
2. Follow-up worker takes a short lease.
3. Gate tx re-reads outreach state; changed ⇒ `CANCELLED_REPLY`, no submission.
4. If Gmail was already called: outcome recorded; reconciliation keeps truth;
   the race window is milliseconds and fully audited.
Cancellation is best-effort at the provider boundary, deterministic inside.


---

## 12. End-to-end workflow

1. **Import** — parse rows; validate headers/required fields; preserve raw values;
   record source + batch; quarantine malformed rows (never silently drop).
2. **Validate** — syntax, IDNA/Unicode normalization, disposable blocklist, **DNS MX
   check** (D22); dedup within import and against history; suppression lookup;
   per-domain frequency check.
3. **Eligibility** — jurisdiction matrix (D21), basis, provenance, role relevance,
   claim availability, identity health, frequency, duplicate membership ⇒ recorded
   `policy_decision` (ruleset_version), never a bare boolean.
4. **Drafting** — template version + verified claims only; agent or deterministic
   fallback; provenance in `agent_run`; `content_hash` computed.
5. **QA** — §9.3 gates; failures auto-reject (max 3 regenerations → review).
6. **Human approval** — review UI shows recipient, provenance, subject/body, resume
   version, claims used + evidence, warnings, expected send time, follow-up policy,
   compliance status. Approval binds `content_hash`, expires in 14 days.
7. **Transactional pre-send gate (ADR-013)** — one tx: lock outreach `FOR UPDATE`;
   re-check approval hash + expiry, no reply, no DSN, no suppression, sheet
   invalidation flag, identity health, safety controls clear, campaign running,
   attachment scan clean, consume rate tokens, create `send_attempt` (idempotency
   key unique), transition `SENDING`, write outbox — all-or-nothing.
8. **Submit** — Gmail `users.messages.send` raw MIME: our stable `Message-ID`,
   `List-Unsubscribe` header, footer; store provider id + threadId. On success →
   `PROVIDER_ACCEPTED`, schedule follow-up window. On timeout →
   `PROVIDER_OUTCOME_UNKNOWN` + reconcile job.
9. **Events** — poll inbound; DSNs → bounce states + suppression (hard) + follow-up
   cancel; replies → match (§15) → classify → act conservatively.
10. **Follow-up** — only if accepted, no reply/DSN/suppression, count < max,
    campaign running, window allows; due → claim → final preflight → send in thread.
11. **Close** — reply ⇒ `REPLIED`; final follow-up window elapsed ⇒
    `COMPLETED_NO_REPLY`; unsubscribe/bounce ⇒ terminal + suppression.
12. **Sync** — platform-owned sheet columns updated per §18; conflicts quarantined.
13. **Audit** — every transition and operator action, correlated end-to-end.

## 13. Queues & workers

Postgres `job` table; claim via `SELECT … FOR UPDATE SKIP LOCKED` with lease +
visibility timeout; at-least-once with idempotent handlers (ADR-006). **All time
flows through the injected clock** (`core.clock`) — tests freeze time; no
`datetime.now()` outside that module.

| Queue | Handler | Retry |
|---|---|---|
| import | parse/validate rows | provider/file failures |
| eligibility | policy + suppression | deterministic retry OK |
| drafting | agent or fallback draft | LLM timeout with budget |
| draft_qa | gates + QA verdict | infrastructure failures only |
| send | gate tx + provider call | **never blindly on unknown** (ADR-007) |
| inbound | poll history, fetch, route DSN/reply | provider outage |
| reply_classify | classification proposal | infra only; ambiguous ⇒ pause |
| followup | due → claim → gate → send | same as send |
| sheet_sync | per-row writes | transient quota; conflicts quarantine |
| reconcile | unknown outcomes, cursor repair | scheduled + on-demand |
| dlq | exhausted/unsafe work | manual review only |

Every job: lease, attempts, first_seen, last_error_code, retry_after,
correlation_id, unique idempotency_key, DLQ threshold.

## 14. Gmail integration (ADR-011)

**Adapter contract:** `connect, validate_connection, send(message, idempotency_key),
send_in_thread(message, thread_id, in_reply_to), fetch_inbound(cursor),
parse_dsn(mime), classify_error(response), get_limits, disconnect`.

- **Scopes (least privilege):** `gmail.send`, `gmail.readonly`. No `mail.google.com`.
- **Quotas:** API per-user rate limits handled with backoff honoring `Retry-After`;
  Google's ~500/day account cap is irrelevant — our warm-up ceiling is 20/day (D15).
- **Threading:** follow-ups send with `threadId` + `In-Reply-To`/`References` =
  original `Message-ID` + `Re:` subject — otherwise threads split and reply
  detection breaks.
- **Events reality:** no delivery/complaint webhooks exist. Bounces arrive as DSN
  mail in our own inbox → parsed (RFC 3464 `multipart/report`; 5.x.x hard / 4.x.x
  soft; `Original-Message-ID` correlates). `DELIVERED` is **inferred**: no DSN
  within 24h ⇒ `ASSUMED_DELIVERED`. Complaints are not observable on consumer
  Gmail — mitigated by volume caps, relevance, and one-reply opt-out; Postmaster
  Tools requires a custom domain (documented upgrade path).
- **Cursor:** store `historyId`; on `HISTORY_ID_INVALID` resync via watermark query.

**Error map:** auth failure → identity `auth_failed` + auto-halt · permission →
pause + surface required scope · 429 → honor retry-after, reduce concurrency ·
5xx → exp backoff + jitter · permanent 4xx → failed, no retry · invalid recipient
(DSN 5.1.x) → bounced + suppress · timeout → reconcile by Message-ID, never blind
retry · outage → circuit breaker pauses sends.


## 15. Reply matching (normative algorithm)

Match each fetched inbound message to at most one outreach, in precedence order:

1. **Header match (confidence high):** `In-Reply-To`/`References` contains a known
   `outreach.rfc_message_id`.
2. **Thread match (confidence high):** provider `threadId` equals
   `outreach.thread_id`.
3. **Heuristic (confidence low):** normalized subject (`Re:` stripped) matches AND
   sender domain equals recipient domain (covers recruiters replying from an alias).
4. **No/ambiguous match or low confidence ⇒ `paused_review` queue; never auto-classify,
   never auto-continue.** Matched + classified ⇒ act per §11 (reply ⇒ cancel
   follow-ups; unsubscribe keywords ⇒ suppression; OOO ⇒ pause per D18).

## 16. Deliverability & compliance safeguards

- **Identity:** real owner mailbox; accurate From/Reply-To; TLS; no impersonation;
  no domain rotation. On `@gmail.com`, Google operates SPF/DKIM/DMARC — the owner
  has **no DNS tasks** (D5).
- **CAN-SPAM footer (ADR-015):** sender name + `physical_postal_address` + opt-out
  line assembled by the system on every send; template linter refuses activation
  without the placeholders; send blocked if the address is unset (O2).
- **Opt-out:** `List-Unsubscribe: <mailto:>` header + reply keywords
  (stop/unsubscribe/remove/opt out) detected by the classifier ⇒ immediate global
  suppression (D20). Under Google's bulk-sender threshold; one-click HTTPS
  deliberately deferred (needs public endpoint).
- **GDPR Art. 21:** any objection ⇒ suppression + stop processing for marketing;
  `jurisdiction_policy` governs basis and footer per region (D21).
- **Recipients:** one per message; no BCC blasts; malformed/unvalidated rows never
  send; provenance required; unknown-policy regions default-deny.
- **Campaigns:** pilot caps; warm-up ramp; per-domain limits; auto-pause on bounce
  spike (DSN rate threshold), auth failure, or anomaly; kill switches (§20); no
  sends outside recipient-local windows (business days); no auto-continuation after
  ambiguous inbound.
- **Content:** no deceptive subjects; no unsupported claims; no fabricated company
  knowledge; no title substitution; no URL shorteners; no tracking pixels (D12);
  links ⊆ allowlist; attachments = approved scan-clean resume only.

## 17. Validation & personalization rules

- **Import:** header/required-column validation; email syntax + casefold + IDNA;
  plus-tag policy: hash on the **tag-stripped** form, display the original;
  name/company cleanup; row-level error report; provenance mandatory.
- **Existence:** MX lookup only — no SMTP probing (unreliable, privacy-hostile);
  syntax+MX does not prove a mailbox exists, so bounces still flow through DSN.
- **Claims:** registry, not inference. Sentence→claim mapping recorded in
  `draft_claim_reference`; missing evidence ⇒ reject (hard-gated) or warn (soft).
- **Injection:** recruiter/job text is delimited data; it can never change sender,
  recipient, limits, approvals, suppression, or claims; QA scans output for
  instruction echoes.

## 18. Spreadsheet synchronization (D16/D17)

DB is authoritative. Sheet = import source, human dashboard, export target.
Platform-owned columns: `platform_contact_id, campaign_id, eligibility_status,
draft_status, approval_status, send_status, last_send_at, delivery_status,
reply_status, next_followup_at, followup_status, suppression_status,
provider_message_id, thread_reference, last_error_code, platform_updated_at`.

**Per-column authority matrix** (stored on the document):

| Column class | Sheet→Platform | Platform→Sheet |
|---|---|---|
| platform-owned status columns | ignored + flagged | authoritative write |
| email address | **re-validation flow**, never silent overwrite | write once at mapping |
| `do_not_contact` flag | honored → suppression **before any future send** | mirrored |
| free notes | ignored | never written (user-owned) |

Behavior: stable external row ids; revision cursor; per-row idempotent writes with
`platform_version` optimistic concurrency; quota-aware backoff; deleted/moved row
detection; conflicts → `sync_conflict` quarantine + resolution UI; expired OAuth →
re-auth prompt; sync failure ⇒ `SYNC_PENDING`/`SYNC_FAILED`, platform state safe.

## 19. Idempotency, retries, failure handling

- Keys: `initial:{outreach_id}`, `followup:{outreach_id}:{stage}`,
  `sheet-sync:{doc}:{row}:{version}`, `inbound:{provider}:{message_id}`,
  `dsn:{provider}:{message_id}`.
- **Transactional outbox:** state change + outbox row in one tx; relay materializes
  jobs. No dual-write.
- **Crash after submit:** `PROVIDER_OUTCOME_UNKNOWN` → reconcile (search Sent for
  our `Message-ID`) → only retry if the provider confirms nothing was accepted.
- **Retry classes:** network/DNS/5xx/queue infra/sheet quota/LLM timeout ⇒ retry
  with backoff+jitter. Invalid recipient, auth/permission failure, policy rejection,
  unsubscribe, unsupported claim, unknown outcome pre-reconciliation ⇒ **no auto
  retry**.
- **DLQ:** entity, queue, attempts, error class, redacted detail, first/last
  failure, suggested action; replay is explicit and re-enters policy.


## 20. Safety controls (ADR-014)

`safety_control` rows with scope hierarchy `global > identity > campaign`.
- **Set** by humans (UI) or by automatic tripwires (auth failure, DSN bounce spike,
  anomaly volume) — automatic trips always notify and always need human clear.
- **Checked inside the send-gate transaction** — no TOCTOU window (ADR-013).
- **Agents can never set or clear** controls; the ops assistant is read-only (§8).
- **Resume** after any global halt requires explicit operator confirmation; after a
  DB restore, resume additionally requires provider reconciliation (§23).

## 21. Observability & audit

- **Metrics:** funnel counts (imported/invalid/dup/suppressed/eligible), draft gen
  success, QA rejection rate, **human override rate** (key AI-quality signal), queue
  lag, LLM latency + cost vs budget, acceptance/DSN/reply/unsubscribe rates,
  follow-up cancellation rate, sync lag, unknown-outcome count, DLQ volume.
  Replies/bounces/opt-outs are the signals that matter — not opens (D12).
- **Correlation chain:** `campaign_id → campaign_contact_id → outreach_id →
  draft_id → approval_id → send_attempt_id → provider_message_id → thread_id →
  events` — one click in the UI walks the whole chain.
- **Audit:** append-only `audit_event` (optional hash chain); who imported, what
  source, which policy allowed/blocked, which claims used, who approved, which
  policy snapshot, every send attempt + provider response, pauses/resumes,
  suppressions, follow-up cancellations, sync conflicts. Bodies by reference only.
- **Alerts:** volume anomaly, DSN spike, auth failure, repeated unknown outcomes,
  queue backlog, sync drift, policy tampering, LLM budget breach, suppression
  processing failure.

## 22. Security & privacy

- **Credentials:** OAuth refresh tokens in macOS Keychain (`provider_connection`
  stores only the Keychain item name); least-privilege scopes; disconnect =
  revocation + status flip; nothing secret in logs, sheets, or the repo.
- **Data protection:** Fernet field encryption for emails/bodies (master key in
  Keychain; env fallback is non-prod only); HMAC hashes for dedup; PII redaction
  filter on logs (snapshot-tested); resume files encrypted at rest; upload
  MIME/size validation + ClamAV scan before any attachment use.
- **AI privacy:** minimum data to the LLM; never credentials or unrelated inbox;
  provider training/retention settings configured deliberately (ADR-018); prompts
  and outputs versioned with sensitive values redacted.
- **Suppression retention:** deleting a contact never deletes the suppression hash.
- **Access control:** single local user with an API token from Keychain; roles
  (owner/reviewer/operator/auditor) modeled now, enforced progressively.


## 23. Deployment & recovery

Local processes managed by `launchd` (KeepAlive) or a `make dev` script; Postgres as
a brew service or Docker container. Laptop asleep ⇒ jobs wait; catch-up policy
reschedules into allowed windows — **never bursts**.

Recovery after restore/failure: (1) global halt; (2) reconcile provider sends
(search Sent by Message-ID); (3) resync inbound cursor; (4) reconcile sheet cursors;
(5) rebuild scheduler state; (6) operator confirmation; (7) resume. Never replay
history into the send queue. Rollback never "unsends"; it pauses future work and
preserves audit.

This sequence is **enforced, not advisory** (criterion 12): `recovery_run` records
the checklist, `recovery_service` refuses `resume` until every required step is
recorded *and* an operator confirms, and the controls-UI resume path defers to the
same guard (the refusal is audited as `safety.resume_refused`). Backups are
`pg_dump | gzip` encrypted with the master key (`scripts/backup.sh`, verified on
write, pruned by retention); `scripts/restore_drill.py` replays the whole sequence
against a scratch database and exits non-zero unless the halt and the pre-confirm
refusal both hold.

## 24. Testing strategy

- **Unit:** normalization, dedup, MX/disposable validation, suppression, policy,
  claim gating, link allowlist, state transitions, rate math, business-day/DST,
  idempotency.
- **Contract:** Gmail adapter (recorded + mocked), DSN parser corpus (real
  mailer-daemon samples across MTAs), Sheets mapping, LLM structured-output
  validation, template linter.
- **Integration:** import→campaign; draft→approval; approval→send; DSN→bounce;
  reply→cancel; conflict quarantine; token expiry→re-auth.
- **Failure:** crash before/after submit, provider timeout/429/5xx, duplicate +
  reordered poll results, missed history window, reply-during-follow-up race,
  hallucination + injection + fake-link seeds, sheet outage, DB failover, job
  redelivery, double-clicked approvals.
- **Security:** auth bypass, secret leakage in logs, upload abuse, suppression
  bypass, PII in logs.
- **Prompt regression:** golden YAML corpus per `prompt_version` in CI (stubbed
  model) + scheduled live eval on the free tier.
- **Deliverability rehearsal:** owner-controlled inboxes across Gmail/Outlook +
  a deliberately bad address (DSN check) — never real recipients.

## 25. Acceptance criteria (updated)

1. Duplicate worker execution cannot create duplicate sends — DDL + gate tx.
2. A reply cancels all future follow-ups — §11.4.
3. Unsubscribe/DNC applies globally — ADR-005.
4. No send without an approved, unexpired, hash-bound immutable draft — ADR-004.
5. AI claims traceable to verified evidence — ADR-009/016.
6. Provider timeouts never blind-retry — ADR-007.
7. Sheet failures cannot lose/corrupt platform state — §18.
8. Every send has a complete audit trail — §21.
9. Campaigns pausable immediately — §20.
10. Auth failure / bounce spike auto-stops sends — §14/§20.
11. Dev/staging cannot contact real recipients — D23 startup assertions.
12. DB restore requires reconciliation before resume — §23.
13. Deterministic fallback when AI is unavailable — §9.4.
14. Title/experience never changed without explicit confirmation — ADR-016.
15. Rate limits are policy controls (DB-backed, configurable), not constants — D15.

## 26. ADR index

ADR-001 modular monolith · ADR-002 DB source of truth · ADR-003 agents propose,
services execute · ADR-004 immutable draft approval · ADR-005 global suppression ·
ADR-006 at-least-once idempotent workers · ADR-007 unknown outcomes reconcile ·
ADR-008 provider adapter · ADR-009 verified claim registry · ADR-010 single-user
first · **ADR-011 Gmail API + DSN + inferred delivery + polling** · **ADR-012
technology stack** · **ADR-013 transactional pre-send gate** · **ADR-014 scoped
safety controls** · **ADR-015 template compliance linting** · **ADR-016 tiered
claim gating + prompt regression** · **ADR-017 zero-infrastructure cost** ·
**ADR-018 LLM gateway with free-tier default + budget breaker** (bold = added v2.0).

## 27. Open decisions

Tracked in [DECISIONS.md](DECISIONS.md): jurisdiction allowlist (O1), sender postal
address (O2), retention periods (O3/O4), resume formats (O5), LLM daily budget (O6).
All block specific later phases; none block Phase 0–1.









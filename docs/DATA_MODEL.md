# AutoMail Data Model (PostgreSQL 16)

**Version:** 4.0 enterprise target

**Status:** Sections 1–8 describe the baseline design reflected in current
migrations/models. Section 9 is a historical migration record, not the new plan.
Sections 10–15 were target designs; the tenancy root (§11) and the operations/
runtime tables of §14 plus `campaign_batch` (§3) now EXIST as of migration
`c3d4e5f6a7b8`, with scope enforcement still pending (see below). The Alembic
migrations/models are authoritative for current columns/constraints; capability
truth lives in [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md).

**Workspace-scope status:** every tenant-owned table listed in §12 now carries a
nullable indexed `workspace_id` (`target_workspace_id` on audit/agent runs),
backfilled to the seeded default workspace. The NOT NULL enforcement and
workspace-scoped uniqueness constraints are the Phase-2 enforcement gate and
land once every command path passes an explicit workspace context.

Types use PostgreSQL names. Use `timestamptz` and the injected clock. Every mutable
business table carries `created_at` and `updated_at`; immutable ledgers carry only
`created_at`. The current `user_account`/`user_id` design is a single-user baseline,
not a sufficient SaaS tenant boundary. The enterprise target scopes all owned data to
an explicit non-null `workspace_id`.

## Conventions

- **IDs:** `uuid primary key default gen_random_uuid()`.
- **PII at rest:** columns marked 🔒 are Fernet-encrypted (key in macOS Keychain,
  ADR-017). Marked columns store ciphertext as `bytea`/`text`.
- **Deduplication hashes:** columns marked `#` are HMACs over normalized values. The
  current baseline derives a domain-separated pepper from the single local Fernet
  master; it is not independent per-workspace key custody. ADR-023 replaces this with
  versioned purpose/workspace keys. Store the hash, not plaintext.
- **Money/cost:** `numeric(12,6)` USD.
- **Enums:** use named PostgreSQL/domain state values defined by the governing table,
  state-machine tests, and migrations; architecture prose is not the enum source.
- **Immutability target:** approvals, audit/policy/delivery/inbound event records and
  explicit draft revisions are append-only. The current `message_draft` baseline still
  updates operational QA fields, so it is not yet the target immutable revision model.

---

## 1. Identity & candidate domain

### `user_account`
The single owner (roles defined now, enforced progressively).
| column | type | notes |
|---|---|---|
| id | uuid | |
| email | text 🔒 | unique |
| display_name | text | |
| role | text | `owner` in practice; enum allows `reviewer`, `operator`, `auditor` |
| tz | text | IANA name, default from system |

### `candidate_profile`
One active profile per user.
| column | type | notes |
|---|---|---|
| id | uuid | |
| user_id | uuid fk | |
| full_name | text | |
| headline | text | e.g. "AI Engineer Intern @ X" — **exact**, never upgraded by AI |
| links_allowlist | jsonb | approved URLs (LinkedIn/GitHub/portfolio) — the *only* URLs drafts may contain |
| default_resume_version_id | uuid fk | nullable |
| preferences | jsonb | tone, length, sign-off |

### `candidate_claim`
Verified facts. Drafts may only use `status='active' and verified_by_user=true`.
| column | type | notes |
|---|---|---|
| id | uuid | |
| profile_id | uuid fk | |
| claim_text | text | human-readable, e.g. "Built a RAG pipeline during my AI engineering internship" |
| claim_type | text | `title`, `employer`, `date_range`, `degree`, `skill`, `project`, `achievement` |
| hard_gated | boolean | derived: true for title/employer/date_range/degree (ADR-016) |
| source | text | `resume_v3`, `user_entry`, … |
| source_date | date | |
| verified_by_user | boolean | default false |
| valid_from / valid_until | date | nullable |
| status | text | `active`, `retired`, `disputed` |

### `resume_asset` / `resume_version`
| column | type | notes |
|---|---|---|
| resume_asset.id | uuid | |
| resume_asset.storage_path | text | local encrypted blob path (ADR-017) |
| resume_asset.mime_type | text | validated; PDF only by default (O5) |
| resume_asset.size_bytes | int | max 5 MB |
| resume_asset.scan_status | text | `pending`, `clean`, `infected`, `scanner_error`, `scanner_unavailable` — pre-send gate requires an attested `clean` |
| resume_asset.scan_sha256 / scanner_name / scanner_version | text | clean-result hash and scanner identity; must be present for approval |
| resume_asset.scan_policy_version / scan_detail / scanned_at | text/timestamptz | policy provenance, bounded diagnostic and attestation time |
| resume_asset.sha256 | text | |
| resume_version.id | uuid | points at asset + `label` ("2026-08 master"), `is_approved` |

### `sending_identity`
One row: the owner's Gmail mailbox.
| column | type | notes |
|---|---|---|
| id | uuid | |
| email | text 🔒 + # | unique |
| display_name | text | exact From name |
| physical_postal_address | text 🔒 | **required before any campaign approval** (CAN-SPAM; D-decision O2) |
| health | text | `healthy`, `auth_failed`, `rate_limited`, `halted` |
| first_send_at | timestamptz | drives warm-up ramp (D15) |
| daily_cap_override | int | nullable; manual expansion only |

### `provider_connection`
OAuth material for Gmail/Sheets.
| column | type | notes |
|---|---|---|
| id | uuid | |
| provider | text | `gmail`, `google_sheets` |
| scopes | text[] | least privilege (ADR-011) |
| refresh_token_ref | text | **Keychain item name, never the token itself** |
| expires_at / status | | `valid`, `expired`, `revoked` |


---

## 2. Contact domain

### `company`
| column | type | notes |
|---|---|---|
| id | uuid | |
| name | text | normalized (case/whitespace/punctuation folded) |
| domain | text | nullable; unique when present |
| attributes | jsonb | |

### `role` / `contact_role`
`role`: id, company_id fk, title, location, raw_description 🔒 (untrusted text —
treated as data, never instructions), source_url nullable.
`contact_role`: contact_id ↔ role_id with `relevance_score numeric`, `matched_by`
(`agent`|`manual`|`rule`).

### `contact`
| column | type | notes |
|---|---|---|
| id | uuid | |
| user_id | uuid fk | tenancy column, present from day one |
| normalized_email_hash | text # | **unique per user** — dedup key |
| email_enc | text 🔒 | raw address |
| display_name / job_title | text | |
| company_id | uuid fk | nullable |
| source_type | text | `csv`, `xlsx`, `sheets`, `manual` |
| source_reference | text | file name / sheet id + row |
| source_collected_at | timestamptz | provenance — **required**; rows without it quarantine |
| region | text | ISO country; feeds `jurisdiction_policy` |
| outreach_basis | text | e.g. `b2b_legitimate_interest`, `opt_in`; must map to policy row |
| tz | text | nullable; drives send windows; fallback: region→tz map, else sender tz |
| status | text | mirrors outreach lifecycle roll-up |

### `contact_attribute`
Arbitrary import columns preserved verbatim: contact_id fk, key, value 🔒,
`original_header text` — the raw row is never destroyed.

### `suppression_entry` (ADR-005)
| column | type | notes |
|---|---|---|
| id | uuid | |
| email_hash | text # | partial unique where active — **hash only, no plaintext needed** |
| scope | text | `email` or `domain` (e.g. block owner's current employer domain) |
| reason | text | `unsubscribe`, `complaint`, `manual`, `hard_bounce`, `legal` |
| source | text | `reply_keyword`, `operator_ui`, `dsn`, … |
| created_by | text | `system` or user id |
| active | boolean | deactivation is operator-only + audited |
| expires_at | timestamptz | nullable; default null = forever |

Survives contact deletion (retention: see O3).

### `jurisdiction_policy` (D21)
| column | type | notes |
|---|---|---|
| region | text | ISO country or `*` default-deny catch-all |
| allowed | boolean | false unless owner allowlists |
| required_basis | text[] | acceptable `outreach_basis` values |
| footer_profile | text | which compliance footer variant is mandatory |
| send_window | jsonb | local-time windows + business-day flag |
| notes | text | e.g. "CA: CASL review required" |

Seeded conservative: `*` → `allowed=false`; US allowed with CAN-SPAM footer; EU/UK
require `b2b_legitimate_interest` + instant objection honoring; CA blocked pending
review. **Not legal advice** — owner confirms with counsel before production.


---

## 3. Campaign domain

### `campaign`
| column | type | notes |
|---|---|---|
| id | uuid | |
| name / description | text | |
| state | enum | lifecycle §11 (DRAFT…COMPLETED, CANCELLED, FAILED_REQUIRING_REVIEW) |
| template_version_id | uuid fk | must be linter-approved (ADR-015) |
| sending_identity_id | uuid fk | |
| max_followups | int | 0–2 (D11) |
| daily_cap | int | ≤ warm-up ceiling at time of send (D15) |
| dry_run | boolean | true = full pipeline, fake submit |
| policy_snapshot | jsonb | frozen ruleset + jurisdiction matrix at approval time |
| approved_by / approved_at | | batch approval by the owner |

### `campaign_contact`
Membership + per-recipient state.
| column | type | notes |
|---|---|---|
| id | uuid | |
| campaign_id / contact_id | uuid fk | **unique(campaign_id, contact_id)** |
| eligibility | text | `pending`, `eligible`, `ineligible:{reason}`, `suppressed` |
| policy_decision_id | uuid fk | why eligible/ineligible — never a bare boolean |

### `campaign_membership_snapshot`
Frozen copy of member list + key contact fields at approval time — later spreadsheet
edits cannot silently change an approved campaign. campaign_id fk, contact_id,
snapshot jsonb, taken_at.

### `campaign_batch`
Optional named slices of a campaign for small pilots: id, campaign_id, label,
size, state.

---

## 4. Messaging domain

### `message_template` / `template_version`
| column | type | notes |
|---|---|---|
| template.id / name | | |
| version.id, template_id fk, version_no | | unique(template_id, version_no) |
| subject_tpl / body_tpl | text | Jinja-ish variables from a **closed variable set** |
| footer_variant | text | which compliance footer is baked in |
| lint_status | text | `pending`,`passed`,`failed:{rule}` — must be `passed` to activate (ADR-015) |
| active | boolean | one active version per template |

### `message_draft` (immutable; ADR-004)
| column | type | notes |
|---|---|---|
| id | uuid | |
| outreach_id | uuid fk | |
| stage | text | `initial`, `followup_1`, `followup_2` — unique(outreach_id, stage) for approved |
| subject / body | text 🔒 | |
| resume_version_id | uuid fk | nullable (follow-ups may omit attachment) |
| content_hash | text | `sha256(subject‖body‖attachments‖sender‖recipient)` — approval binds this |
| origin | text | `deterministic`, `agent`, `manual` |
| agent_run_id | uuid fk | nullable; full provenance when AI-generated |
| qa_status | text | `pending`, `passed`, `warned`, `rejected:{rule}` |
| warnings | jsonb | shown in review UI |

### `draft_claim_reference`
draft_id fk, claim_id fk, span note — every candidate-describing sentence maps here;
hard-gated claim types missing a row ⇒ deterministic reject (ADR-016).

### `approval` (immutable)
| column | type | notes |
|---|---|---|
| id | uuid | |
| draft_id | uuid fk | |
| content_hash | text | must equal draft.content_hash at send time |
| decision | text | `approved`, `rejected` |
| decided_by | text | owner |
| expires_at | timestamptz | default now+14 days; expired ⇒ re-draft |
| note | text | |

### `outreach`
One row per (campaign_contact, initial message); follow-ups hang off it.
| column | type | notes |
|---|---|---|
| id | uuid | |
| campaign_contact_id | uuid fk | unique — one initial send per membership |
| state | enum | per-recipient lifecycle §11 incl. `ASSUMED_DELIVERED`, `COMPLETED_NO_REPLY` |
| rfc_message_id | text | stable `<uuid@automail.local>` generated pre-send, unique |
| provider_message_id / thread_id | text | from Gmail response |
| followup_count | int | ≤ campaign.max_followups |
| next_action_at | timestamptz | scheduler hint |
| version | int | optimistic concurrency |

### `send_attempt`
| column | type | notes |
|---|---|---|
| id | uuid | |
| outreach_id / stage | | **unique(outreach_id, stage)** — duplicate execution impossible |
| idempotency_key | text | unique — `initial:{outreach_id}`, `followup:{outreach_id}:{stage}` |
| gate_snapshot | jsonb | what the transactional preflight saw (ADR-013) |
| provider_request_id | text | |
| result | text | `accepted`,`rejected`,`timeout_unknown`,`cancelled_{reason}` |
| error_class | text | normalized provider error map (§14) |

### `delivery_event`
Normalized: id, outreach_id fk, kind (`accepted`,`dsn_hard`,`dsn_soft`,
`assumed_delivered`,`reply`,`unsubscribe_keyword`,`ooo`), raw_ref, occurred_at,
**unique(provider, external_key)** for dedup. (No `delivered`/`complaint` webhook
kinds exist on Gmail — ADR-011.)

### `conversation_thread` / `inbound_message`
thread: id, outreach_id fk nullable (null until matched), provider_thread_id unique,
state (`active`,`paused_review`,`closed`).
inbound (immutable): id, thread_id fk, provider_message_id unique, rfc_message_id,
in_reply_to, from_hash #, classification + confidence (nullable until classified),
received_at, body_ref 🔒 (retention O4).

### `followup_schedule`
| column | type | notes |
|---|---|---|
| id | uuid | |
| outreach_id / stage | | unique(outreach_id, stage) |
| state | enum | follow-up lifecycle §11 incl. `cancelled_complaint` |
| due_at | timestamptz | business-day, recipient tz (contact.tz chain) |
| claimed_by / lease_expires_at | | worker lease |


---

## 5. Spreadsheet domain

### `spreadsheet_connection` / `spreadsheet_document`
connection: id, provider `google_sheets`, provider_connection fk, status.
document: id, connection fk, external_id (Sheet file id) unique, title, sheet_tab,
header_map jsonb (column letter → semantic field), direction_matrix jsonb (§18
authority per column), last_seen_revision.

### `spreadsheet_row_mapping`
| column | type | notes |
|---|---|---|
| id | uuid | |
| document_id / external_row_id | | **unique(document_id, external_row_id)** |
| contact_id fk / outreach_id fk nullable | | |
| platform_version | int | optimistic concurrency token written to sheet |
| last_synced_at / last_platform_updated_at | | conflict detection pair |

### `sync_cursor` / `sync_attempt` / `sync_conflict`
cursor: document_id, cursor value (revision token), unique per document.
attempt: id, row_mapping fk, idempotency key
`sheet-sync:{document}:{row}:{platform_version}` unique, result, error_class.
conflict: id, row_mapping fk, sheet_value, platform_value, detected_at,
resolution (`platform_wins`,`sheet_wins`,`manual`) nullable until resolved —
**quarantined, never silently overwritten** (D17).

---

## 6. Reliability & audit domain

### `job` (the queue; ADR-012)
| column | type | notes |
|---|---|---|
| id | uuid | |
| queue | text | import, eligibility, drafting, draft_qa, send, inbound, reply_classify, followup, sheet_sync, reconcile, dlq |
| payload | jsonb | ids only — no PII bodies |
| run_at / visible_at | timestamptz | delay + visibility timeout |
| lease_owner / lease_expires_at | | `FOR UPDATE SKIP LOCKED` claim |
| attempts / max_attempts | int | DLQ at max |
| last_error_code / retry_after | | |
| correlation_id | uuid | traces the whole chain |
| idempotency_key | text | **unique** — redelivery-safe |
| first_seen_at | timestamptz | |

### `outbox_event` / `inbox_event`
outbox: id, kind, payload jsonb, occurred_at, published_at nullable — inserted in the
same transaction as the state change (transactional outbox invariant; relay
materializes `job` rows). inbox: dedup record for consumed external events
(provider message ids, sheet revision ids), unique(provider, external_id).

### `idempotency_record`
key unique, scope, result jsonb, created_at — for non-job idempotent operations
(approval clicks, sync writes).

### `dead_letter_item`
job fk, entity_id, queue, attempts, error_class, redacted_detail, first_failed_at,
last_failed_at, suggested_action, state (`open`,`replayed`,`discarded`) —
replay is operator-explicit and re-enters policy checks.

### `rate_limit_bucket`
| column | type | notes |
|---|---|---|
| key | text | `identity:{id}:day`, `domain:{domain}:day`, `campaign:{id}:day` — unique |
| tokens / capacity | int | token bucket |
| refill_rate / updated_at | | consumption is `UPDATE … WHERE tokens>=1 RETURNING` inside the gate tx |

### `safety_control` (ADR-014)
| column | type | notes |
|---|---|---|
| scope / scope_id | text / uuid | `global` > `identity` > `campaign` hierarchy |
| halted | boolean | checked inside the send-gate transaction (no TOCTOU) |
| reason / set_by / set_at | | set_by must be a human id, never an agent |
| cleared_by / cleared_at | | resume requires explicit confirmation + audit |

### `policy_decision` (immutable)
id, entity (`contact`/`outreach`/`campaign`), decision (`allow`,`deny`,`warn`),
ruleset_version (hash of policy code+config), reasons jsonb, jurisdiction row ref,
created_at.

### `agent_run`
Contract §9.2 persisted: request_id unique, agent, entity_id, input_snapshot_hash,
output jsonb, output_schema_version, model_id, prompt_version, confidence, warnings,
evidence_refs, tokens_in/out, cost_usd, created_at, expires_at.

### `audit_event` (immutable, append-only)
id, actor (`user:{id}`|`system:{worker}`|`agent:{run}`), action, entity_type,
entity_id, correlation chain ids (campaign→outreach→draft→approval→attempt),
detail jsonb (hashes/refs, **not** bodies), prev_hash / hash — optional hash chain
for tamper evidence, created_at. No updates, no deletes.

---

## 7. Master uniqueness constraints (enforced in DDL)

1. `contact(user_id, normalized_email_hash)` — one canonical contact per address.
2. `suppression_entry(email_hash) where active` — one active suppression per address.
3. `message_draft(outreach_id, stage) where approved` — one approved draft per stage.
4. `send_attempt(outreach_id, stage)` + `send_attempt(idempotency_key)` — one execution.
5. `delivery_event(provider, external_key)` — event dedup.
6. `spreadsheet_row_mapping(document_id, external_row_id)` — one mapping per row.
7. `campaign_contact(campaign_id, contact_id)` — no duplicate membership.
8. `job(idempotency_key)` — worker redelivery safety.
9. `followup_schedule(outreach_id, stage)` — one plan per stage.
10. `inbound_message(provider_message_id)` — poll redelivery safety.

## 8. Retention (proposals — O3/O4)

Contact PII: purge 12 months after last engagement; suppression **hash** retained.
Inbound bodies: redact after 90 days; keep headers/classification. Audit: keep for
the life of the system. LLM payloads: governed by provider settings (no-training,
min retention) — see ADR-018.

---

## 9. Historical schema amendments (legacy v2.x phase labels)

This section records migrations already present in the repository. “Phase” below is a
historical label from the old plan, not a reference to IMPLEMENTATION_PLAN v4.

### 9.1 v2.1 / legacy Phase 1 (2026-08-14)

1. **Added `import_batch` / `import_row`** — provenance and quarantine needed a home:
   raw row values, status (`imported`/`duplicate`/`quarantined`), error codes.
2. **Added `contact.validation` (jsonb)** — import-time snapshot `{syntax_ok,
   mx_status, disposable, checked_at}`; eligibility reads it instead of re-running DNS.
3. **`contact_source` folded into `contact`** (`source_type` / `source_reference` /
   `source_collected_at` columns) — one import source per contact in practice.
4. Items not present in this migration were added by later legacy migrations as
   summarized below; this line is historical, not current status.
5. Phase 1 `delivery_event` kinds: `accepted` only; DSN kinds (`dsn_hard`,
   `dsn_soft`), `reply`, and `unsubscribe_keyword` arrived with the Phase-2
   inbound pipeline.
6. `suppression_entry` gained the DDL partial unique index
   `uq_suppression_active_email` (one active row per email hash) — constraint #2 is
   now structural, as intended.

---

### 9.2 v2.2 / legacy Phase 2 (2026-08-14)

Migration `0003` added the tables that v2.1 had deferred to Phase 2 (ADR-011):
`provider_connection` (OAuth reference + Gmail `history_id` cursor), `inbox_event`
(poll rededup), `inbound_message` (matched inbound rows only — unrelated personal
mail is never stored). `provider_connection` is also where the
auth-tripwire state drives identity halts.

At this historical point, `conversation_thread`/`followup_schedule`,
`spreadsheet_*`/`sync_*`, and `agent_run` were not yet present; later migrations below
added them. `campaign_batch` remains a v4 target.

`ProviderResult` gained `thread_id` (Gmail threading) and `retry_after_seconds`;
`ProviderMessage` carries the `List-Unsubscribe` mailto (set in RFC 822 headers,
DECISIONS D20).

---

### 9.3 v2.3 / legacy Phase 3 (2026-08-18)

Migration `0005` landed the tables DATA_MODEL §9.2 had deferred to Phase 3:

1. **`conversation_thread`** — reply-match tracking (ARCH §15). Columns:
   `id`, `outreach_id` (nullable — matched lazily), `provider_thread_id`
   **unique**, `state` (`active` | `paused_review` | `closed`), `created_at`.
   Low-confidence or ambiguous inbound lands here with `state='paused_review'`
   and is never auto-classified (D19).
2. **`inbound_message` additions** — `conversation_thread_id` (FK →
   `conversation_thread`), `classification_confidence` (numeric(4,3)),
   `classification_rationale` (text). The existing `thread_id` column remains
   the raw provider thread string. Classification values expanded to:
   `reply`, `unsubscribe`, `ooo`, `bounce_unmatched`, `ambiguous`,
   `dsn_unmatched`, `dsn_hard`, `dsn_soft`.
3. **`followup_schedule`** + campaign follow-up policy columns
   (`campaign.followup_template_version_id`, `campaign.followup_delay_days`)
   landed one migration earlier (`0004`, Phase 3a) — see ARCH §11.3.
4. `ProviderMessage` gained follow-up threading fields (`in_reply_to`,
   `references`, `thread_id`); `GmailTransport.send_raw` accepts `thread_id`.

At this historical point, spreadsheet/sync and `agent_run` were still pending; later
migrations below added them. `campaign_batch` remains a v4 target.

---

### 9.4 v2.4 / legacy Phase 4 (2026-08-18)

Migration `0006` landed the table DATA_MODEL §9.2 had deferred to Phase 4:

1. **`agent_run`** (ARCH §9.2 contract, ADR-018) — immutable LLM provenance:
   `request_id` (unique), `agent`, `entity_id`, `input_snapshot_hash`, `output`
   jsonb, `output_schema_version`, `model_id`, `prompt_version`, `confidence`
   (numeric(4,3)), `warnings` jsonb, `evidence_refs` jsonb, `tokens_in`/`tokens_out`,
   `cost_usd` (numeric(12,6)), `expires_at` (default now+7d), `created_at`.
   The daily budget breaker sums `cost_usd` for the current clock day; rows are
   persisted only for schema-validated AND QA-gated outputs — a rejected agent
   attempt is rolled out via savepoint, never audited.
2. **`message_draft.agent_run_id`** — nullable FK → `agent_run.id`; full provenance
   when `origin='agent'`. `qa_status` values unchanged (`passed`/`warned`/
   `rejected:{rule}`), now produced by the deterministic QA pipeline
   (`draft_qa` worker queue) instead of only at draft creation.

At this historical point, spreadsheet/sync was pending; a later migration added its
baseline. `campaign_batch` remains a v4 target.

### 9.5 legacy Phase 5 spreadsheet baseline

Migration `7e41a9c0d201_phase5_spreadsheet_domain.py` added spreadsheet document,
column-mapping, row-state/conflict and sync-run domain tables. This proves a baseline
schema exists; it does not prove enterprise credential custody, continuous “live” sync,
or production scheduling health.

### 9.6 legacy Phase 6 recovery, retention and settings baseline

Migration `9b2c4d5e6f70_phase6_recovery_and_retention.py` added recovery/retention
baseline records, and `a7f3c9e1b2d4_settings_integrations.py` added integration/settings
schema. Current implementation evidence remains `PARTIAL` where operations, recurring
bootstrap, enterprise identity/secrets, or UI workflows are incomplete.

---

## 10. Grounded-agent and workflow target (not implemented)

These are normative targets for the enterprise implementation plan. They are not
claims about the current migrations.

1. Rename/split `contact.job_title` semantics into `contact.recruiter_title`. Add a
   separate `target_role` entity with campaign/row scope, title, location, source URL,
   encrypted raw description, and description hash.
2. Add `company_source(company_id, canonical_url, source_type, trust_tier, enabled)`;
   `research_snapshot(company_source_id, fetched_at, content_hash, encrypted_body_ref,
   status)`; and `research_fact(snapshot_id, fact_text, source_quote, source_location,
   confidence, valid_until, status)`.
3. Add `match_proposal(contact_id, company_id, target_role_id, score, claim_ids,
   research_fact_ids, rationale, agent_run_id)` and
   `draft_evidence_reference(draft_id, research_fact_id, span_note)`.
4. Add immutable draft revisioning: `message_draft.revision_no`, `supersedes_draft_id`,
   and unique `(outreach_id, stage, revision_no)`. Only one revision per stage may have
   an unexpired approval.
5. Add explicit resume delivery selection: mode (`attachment` or `allowlisted_link`),
   selected `resume_version_id` or exact URL, approved file/content hash, display name,
   MIME type, and size. Approval/content hash binds the complete selection.
6. Promote `campaign_batch` from optional to required for large campaigns; snapshot
   selected contacts, target role, research policy, attachment mode, daily cap, and
   follow-up policy.
7. Add durable recurring-job identity/heartbeat state for scheduler and inbound polling,
   so deployment health can prove that reply and follow-up automation is running.
8. Add `recipient_envelope` (or immutable snapshot columns) binding contact id, source
   row, recipient email hash, canonical company, recruiter title, target role, candidate
   profile version, research-set hash, and style/template versions to one preparation job.
9. Add `message_plan` for scoped evidence-id selections and `draft_sentence` for the
   typed sentence ledger: ordinal, sentence type (`fact`, `intent`, `courtesy`,
   `connective`), encrypted text, evidence ids, render rule/version, and verification
   status. Send eligibility requires complete coverage of every factual sentence.
10. Add `voice_profile` with approved samples/preferences/forbidden phrases and an
    immutable version. Style variation may not change envelope or evidence fields.
11. Manual recruiter entry continues to use `contact.source_type='manual'`; persist a
    provenance note and optional external/source reference, then run the same import
    validation, deduplication, suppression, and jurisdiction services as every other
    intake path.

---

## 11. Organization, workspace, identity and authorization target

> **Implemented (baseline):** these tables exist and the default self-hosted
> installation is seeded deterministically (migration `c3d4e5f6a7b8`; runtime
> re-bootstrap in `app.services.tenancy`). OIDC login, session table and RLS
> remain targets; community mode resolves the local owner principal against the
> default workspace via `resolve_community_context`.

### `organization`

| column | type | notes |
|---|---|---|
| id | uuid | opaque primary key |
| slug | text | unique installation-wide; mutable only through audited command |
| display_name | text | |
| status | text | `active`, `suspended`, `deleting` |
| settings | jsonb | non-secret defaults only |

### `workspace`

| column | type | notes |
|---|---|---|
| id | uuid | |
| organization_id | uuid fk | indexed |
| slug | text | unique within organization |
| display_name | text | |
| status | text | `active`, `halted`, `deleting` |
| data_region | text | descriptive/config policy; no residency claim by itself |
| policy_bundle_id | uuid fk | current default bundle |
| encryption_key_version | int | key reference/version, never key material |

### `principal`

Human or service identity independent of workspace membership.

| column | type | notes |
|---|---|---|
| id | uuid | |
| kind | text | `human`, `service` |
| issuer | text | OIDC issuer or `local` |
| subject | text | issuer-scoped subject; unique with issuer |
| display_name | text | |
| email_enc / email_hash | text | nullable for services |
| status | text | `active`, `disabled` |

### `workspace_membership`

| column | type | notes |
|---|---|---|
| workspace_id / principal_id | uuid fk | composite PK/unique |
| role_id | uuid fk | default permission set |
| status | text | `active`, `suspended` |
| granted_by | uuid fk | principal |

### `role`, `permission`, `role_permission`

Permissions are stable capability strings, e.g. `contact.write`, `draft.review`,
`draft.approve`, `send.queue`, `safety.resume`, `pii.export`, `policy.admin`,
`audit.read`. Route/UI role checks are insufficient; application commands authorize
capabilities with a workspace context.

### `service_credential`

Store only a credential hash/key id, prefix, scopes/permissions, workspace id,
expiry, last-used time, status, creator and rotation/revocation audit references.

### `session` (`TARGET`)

Hashed opaque session id, principal, issued/expiry/revoked timestamps, auth context,
CSRF binding and minimal device metadata. Do not persist IdP tokens unless required;
if persisted, encrypt and rotate them as secrets.

### Migration rule

The existing `user_account` becomes a principal/profile reference. The default
self-hosted migration creates one organization/workspace and membership, then backfills
workspace ids. No tenant-owned table may remain nullable before workspace-aware mode is
enabled.

---

## 12. Workspace scoping and integrity rules

Every tenant-owned table receives non-null `workspace_id`, including contacts,
companies, candidate profiles/claims/resumes, target roles, research, campaigns,
outreach, drafts, approvals, jobs, provider connections, sync documents, safety
controls, policy decisions, operations, agent runs and audit events.

Rules:

1. Natural/business uniqueness includes workspace: `(workspace_id, email_hash)`,
   `(workspace_id, company_domain)`, `(workspace_id, idempotency_key)`, etc.
2. Cross-entity relations use composite `(workspace_id, id)` foreign keys where
   practical, or triggers/repository checks where PostgreSQL limitations apply.
3. Jobs, outbox and inbox rows carry workspace and payload schema version.
4. Object/blob keys start with a non-guessable workspace scope and store content hash;
   authorization never relies on path secrecy.
5. Audit actor and target workspace are explicit; installation-admin access remains
   exceptional and audited.
6. PostgreSQL RLS policy uses transaction-local workspace/principal context for
   supported enterprise roles. Migration/backup roles bypass RLS but cannot serve API
   traffic.
7. Cache keys, metrics, exports, support bundles and model calls preserve workspace
   isolation and avoid PII labels.
8. Cross-workspace negative tests cover HTTP, service, repository, worker, export,
   provider and object-storage paths.

---

## 13. Grounded compiler and evidence tables

### `recipient_envelope`

Immutable record: workspace, contact/source-row/version, encrypted recipient display
fields/hash, company/version, recruiter title, target role/version, candidate profile
version, research-set hash, resume-selection hash, voice/template/policy/compiler
versions, canonical payload hash and creation time.

### `evidence_atom`

| column | type | notes |
|---|---|---|
| id / workspace_id | uuid | |
| subject_type / subject_id | text / uuid | candidate, company, role, recipient, system |
| predicate | text | controlled vocabulary |
| canonical_value_enc | text | encrypted when sensitive |
| approved_renderings | jsonb | versioned safe variants |
| source_type / source_id | text / uuid | provenance |
| source_quote_enc / source_location | text | minimum necessary |
| observed_at / valid_from / valid_until | timestamptz | |
| confidence_class | text | descriptive, never authority |
| verification_status | text | `proposed`, `active`, `expired`, `disputed`, `retired` |
| verified_by / verified_at | uuid / timestamptz | |
| content_hash | text | immutable payload hash |

Candidate claims can be migrated/adapted into this common evidence interface without
losing their existing verification semantics.

### `message_plan`

Immutable recipient-envelope id/hash, selected evidence ids, ask/tone/length choices,
agent run, schema/compiler/policy versions, validation state and payload hash.

### `draft_sentence`

Unique `(draft_id, ordinal)`: sentence type, encrypted text, evidence ids, render rule,
entity/number/date extraction, verification result/reasons and content hash. Every
factual sentence in a send-eligible draft must have compatible active evidence.

### `draft_revision`

The current `message_draft` evolves into explicit revisioning with
`supersedes_draft_id`, revision number, envelope id/hash, plan id, sentence-ledger hash,
evidence-set hash, subject/body ciphertext, QA result, model/compiler/template/voice/
policy versions and content hash. Unique `(outreach_id, stage, revision_no)`.

### `approval`

Approval references one draft revision and repeats/binds content, envelope, evidence,
attachment, policy and compiler hashes plus actor, decision, expiry and revocation
reason. Only one active unexpired approval per outreach stage; changes create a new
revision/approval rather than update immutable rows.

### `agent_evaluation_run` / `agent_evaluation_case`

Persist evaluation bundle version, model/prompt/schema/compiler/policy versions,
corpus digest, environment, aggregate metrics, case outcome/reason, release candidate
and timestamps. Store sensitive fixture payloads in controlled test artifacts rather
than general production audit where possible.

---

## 14. Operations, policy and secrets target

> **Implemented (baseline):** `operation`, `recurring_job` and
> `worker_heartbeat` exist (migration `c3d4e5f6a7b8`) with services, stable
> error codes (`app.domain.error_codes`) and a workspace-scoped
> `/api/v1/operations` API. Beats bootstrap paused and activate explicitly
> (`python -m app.workers.recurring --enable <names>`). `policy_bundle`,
> `policy_rule_version`, `secret_reference` and `workspace_key` remain targets.

### `operation`

Durable user-visible asynchronous operation: workspace, type, target, idempotency key,
state, current step, progress counts, stable error code, requester and timestamps.

### `recurring_job` and `worker_heartbeat`

Track schedule identity, workspace/global scope, interval/next run, last materialized,
lease/leader, status and error. Heartbeats track process role/version, queue set,
started/last-seen, readiness and redacted detail.

### `policy_bundle` / `policy_rule_version`

Immutable bundle digest and component versions for eligibility, research, grounding,
model, retention, rate, compliance and approval rules. `policy_decision` records the
bundle id/hash, evaluated-input hash, decision and stable reasons.

### `secret_reference`

Metadata only: workspace/integration, provider kind, external secret id/path, key
version, purpose, status, rotated/verified times. Secret plaintext never enters this
table.

### `workspace_key`

Reference/version/status for a workspace DEK wrapped by an external/installation KEK;
wrapped material may be stored only if the chosen envelope scheme permits it. Rotation
supports active/decrypt-only/retired states and auditable backfill progress.

---

## 15. Data lifecycle and deletion target

- retention policy is versioned per workspace and data class;
- deletion/export/correction are durable operations with authorization and audit;
- contact deletion preserves suppression/dedup behavior according to policy;
- immutable audit may redact content while retaining event/hash metadata;
- research/source and model payload retention is explicit and provider-aware;
- object blobs and database references are reconciled by periodic integrity jobs;
- workspace deletion uses staged halt, export option, credential revocation,
  cryptographic/key handling, data purge and completion evidence;
- backup retention may outlive online deletion according to documented policy and
  restore-time deletion replay.

This data model supports compliance workflows; it does not itself constitute legal
compliance or certification.



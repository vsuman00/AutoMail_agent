# AutoMail Data Model (PostgreSQL 16)

**Version:** 2.0 (2026-08-14) — normative schema reference for implementation.
Types use PostgreSQL names. `timestamptz` everywhere; all times via the injected
clock (see ARCHITECTURE §13). Every business table carries `created_at` and
`updated_at` unless noted. `user_account` is present from day one even though the
deployment is single-user, so the schema never has to be re-rooted later.

## Conventions

- **IDs:** `uuid primary key default gen_random_uuid()`.
- **PII at rest:** columns marked 🔒 are Fernet-encrypted (key in macOS Keychain,
  ADR-017). Marked columns store ciphertext as `bytea`/`text`.
- **Deduplication hashes:** columns marked `#` are `HMAC_SHA256(key, normalized_value)`,
  a *different* key than the encryption key. Store hash, not plaintext.
- **Money/cost:** `numeric(12,6)` USD.
- **Enums:** Postgres enums, one per state machine, values exactly as in
  ARCHITECTURE §11.
- **Immutability:** `message_draft`, `approval`, `audit_event`, `policy_decision`,
  `delivery_event`, `inbound_message` have no `updated_at` and are protected by
  `REVOKE UPDATE` (defense in depth; app never updates them).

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
| resume_asset.scan_status | text | `pending`, `clean`, `infected`, `unscannable` — pre-send gate requires `clean` |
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

## 9. Amendments in v2.1 (Phase 1 implementation, 2026-08-14)

1. **Added `import_batch` / `import_row`** — provenance and quarantine needed a home:
   raw row values, status (`imported`/`duplicate`/`quarantined`), error codes.
2. **Added `contact.validation` (jsonb)** — import-time snapshot `{syntax_ok,
   mx_status, disposable, checked_at}`; eligibility reads it instead of re-running DNS.
3. **`contact_source` folded into `contact`** (`source_type` / `source_reference` /
   `source_collected_at` columns) — one import source per contact in practice.
4. **Deferred to later phases** — now landing per their phase (see §9.2 for which
   landed in Phase 2).
5. Phase 1 `delivery_event` kinds: `accepted` only; DSN kinds (`dsn_hard`,
   `dsn_soft`), `reply`, and `unsubscribe_keyword` arrived with the Phase-2
   inbound pipeline.
6. `suppression_entry` gained the DDL partial unique index
   `uq_suppression_active_email` (one active row per email hash) — constraint #2 is
   now structural, as intended.

---

## 9.2 Amendments in v2.2 (Phase 2, 2026-08-14)

Migration `0003` added the tables that v2.1 had deferred to Phase 2 (ADR-011):
`provider_connection` (OAuth reference + Gmail `history_id` cursor), `inbox_event`
(poll rededup), `inbound_message` (matched inbound rows only — unrelated personal
mail is never stored). `provider_connection` is also where the
auth-tripwire state drives identity halts.

Still explicitly deferred (their phases): `conversation_thread` + `followup_schedule`
(Phase 3), `spreadsheet_*` + `sync_*` (Phase 5), `agent_run` (Phase 4), `campaign_batch`
(optional).

`ProviderResult` gained `thread_id` (Gmail threading) and `retry_after_seconds`;
`ProviderMessage` carries the `List-Unsubscribe` mailto (set in RFC 822 headers,
DECISIONS D20).

---

## 9.3 Amendments in v2.3 (Phase 3, 2026-08-18)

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

Still explicitly deferred (their phases): `spreadsheet_*` + `sync_*` (Phase 5),
`agent_run` (Phase 4), `campaign_batch` (optional).

---

## 9.4 Amendments in v2.4 (Phase 4, 2026-08-18)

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

Still explicitly deferred (their phases): `spreadsheet_*` + `sync_*` (Phase 5),
`campaign_batch` (optional).




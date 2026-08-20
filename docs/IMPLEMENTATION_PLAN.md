# AutoMail Implementation Plan

**Version:** 2.0 (2026-08-14). Companion to [ARCHITECTURE.md](ARCHITECTURE.md).
This plan delivers a **personal, single-user** platform with **$0 infrastructure**
(only optional LLM spend). Phases are sequential; each has hard exit criteria.
**Do not start Phase N+1 with Phase N criteria unmet.**

## How to read this plan

- Tasks reference architecture sections (§) and ADRs.
- "Gate" = a checklist the owner runs before moving on.
- Effort assumes one developer, part-time. Adjust freely; order matters more than dates.

## Environment matrix (D23)

| env | provider | recipients | purpose |
|---|---|---|---|
| dev | **fake adapter only** | none | unit/integration tests; the fake adapter simulates accept, DSN bounce, delay, timeout |
| staging | Gmail API | **allowlist**: owner's own test inboxes (gmail + outlook + a domain that hard-bounces) | end-to-end rehearsal |
| prod | Gmail API | real recruiters | disabled by default; enabled only after the prod-readiness gate (Phase 2) |

Environment is enforced by config + a startup assertion: dev refuses to boot with a
Gmail connection configured; staging refuses to send to non-allowlisted addresses.

## Target repository layout

```text
app/
  api/            # FastAPI routers (control plane)
  ui/             # Jinja2 + HTMX templates (review/approve dashboard)
  core/           # clock, config, crypto (Fernet + keyring), logging/redaction
  db/             # engine, session, Alembic migrations
  domain/         # state machines, policy engine, eligibility, template linter
  agents/         # gateway + research, drafting, QA, reply-classification agents
  providers/      # email adapter: gmail.py, fake.py; sheets adapter
  workers/        # job runner, handlers per queue, scheduler, outbox relay
  sync/           # spreadsheet sync engine
  observability/  # metrics, audit writers, alerts
tests/            # unit / contract / integration / failure / security
docs/             # this documentation set
scripts/          # bootstrap, backup, restore-drill
```

## Tooling (all free)

Python 3.13 (uv-managed venv), ruff + mypy, pytest (+pytest-asyncio,
freezegun, httpx mocks), Alembic, pre-commit. **Postgres 16 via Docker**
(`docker compose up -d db` — owner-chosen; Docker Desktop is free for personal
use). ClamAV optional for attachment scanning.

## Definition of done (every phase)

- mypy strict on changed modules; ruff clean.
- New state transitions have unit tests; new worker handlers have idempotency tests.
- Audit events emitted for every state change and operator action.
- Docs updated in the same commit as behavior changes.


---

## Phase 0 — Decisions, accounts, bootstrap (docs → runnable skeleton)

**Goal:** every prerequisite that costs $0 and blocks later phases.

- [ ] Confirm DECISIONS.md; fill O1 (jurisdiction allowlist) and O2 (postal address). **(owner)**
- [ ] Google Cloud project (free): enable **Gmail API** + **Sheets API**; OAuth consent
      screen (external, testing mode is fine for one user); create OAuth desktop client.
      **(owner — step-by-step in [SETUP_GUIDE.md](SETUP_GUIDE.md))**
- [ ] (Optional, free) Google AI Studio key for Gemini free tier; and/or install Ollama. **(owner)**
- [x] `git init`; pre-commit (ruff, mypy, trailing whitespace); CI = GitHub Actions free tier.
- [x] Bootstrap script: Postgres 16 **in Docker**, `automail_dev` + `automail_test` DBs,
      `.env.example` (no secrets in repo), keyring master-key generation.
- [x] FastAPI skeleton: health endpoint, config loading, clock abstraction, logging
      with PII redaction filter, Alembic initial migration (user_account only).

**Gate 0:** ✅ `pytest` 18/18 green (incl. migration up/down/up + uniqueness against
Docker Postgres); `alembic upgrade head` clean; ruff + ruff-format + mypy-strict clean;
live `/api/healthz` smoke-tested. Remaining Phase-0 items are the three owner steps above.

---

## Phase 1 — Safe vertical slice (fake provider; ADR-004/013 proven end-to-end)

**Goal:** import 10–25 rows → validate → deterministic template draft → human approval
→ fake send → full audit. No AI yet, no Gmail yet.

- [x] Schema migration 1: identity + contact + campaign + messaging core tables
      (migration 0002; 32 tables incl. `job`, `outbox_event`, `send_attempt`,
      `policy_decision`, `audit_event`, `safety_control`, `rate_limit_bucket`).
- [x] CSV/XLSX import service: header validation, required columns, email
      normalization (casefold, IDNA, plus-tag policy), row quarantine, provenance required.
- [x] Free validation (D22): syntax, disposable blocklist (vendored list), DNS MX
      lookup via dnspython with caching; results stored on `contact.validation`.
- [x] Dedup by `normalized_email_hash`; suppression check; eligibility engine v1
      emitting `policy_decision` rows (ruleset version recorded).
- [x] Template engine + **template linter** (ADR-015): refuses unknown variables,
      deceptive subjects, missing `{{sender_address}}`/`{{opt_out_line}}`.
- [x] Deterministic drafting (no AI): template + verified claims only; `content_hash`.
- [x] Review UI v1 (Jinja + HTMX): dashboard, import, campaigns, draft detail with
      claims/evidence/warnings, controls (halt/resume), outreach audit page.
- [x] Job table + worker runner (SKIP LOCKED, leases, attempts, backoff, DLQ).
- [x] Send orchestrator + **transactional pre-send gate** (ADR-013) + fake provider
      adapter (scripted accept/reject/timeout) behind the adapter contract.
- [x] Safety controls (ADR-014): global halt checked inside the gate transaction;
      resume requires typed confirmation.
- [x] Audit trail: correlation chain campaign→outreach→draft→approval→attempt
      (asserted in tests).

**Gate 1:** ✅ **68/68 tests pass** against Docker Postgres, incl. the failure
suite (marked `failure`): duplicate execution = 1 provider call; unapproved /
tampered / expired drafts blocked; global halt blocked; suppressed contact blocked;
campaign-not-running blocked; crash-after-gate ⇒ `PROVIDER_OUTCOME_UNKNOWN` with
**zero** resubmission (ADR-007); rate-limit exhaustion ⇒ requeue, no send; enqueue
idempotent; audit chain complete. ruff + ruff-format + mypy-strict clean; live UI
smoke test (seed → import 2 contacts → all pages 200) passed.


---

## Phase 2 — Controlled production MVP (real Gmail, tiny volume)

**Goal:** real sends to **allowlisted test inboxes only** (staging), then owner's
first real pilot batch (≤10 recipients) with caps.

- [x] Gmail adapter behind a transport seam (google-api-python-client): OAuth
      installed-app flow (`scripts/gmail_auth.py` → refresh token in Keychain),
      scopes `gmail.send` + `gmail.readonly`; raw MIME with our stable `Message-ID`
      + `List-Unsubscribe`; captures provider message id + threadId.
- [x] Provider error map (ARCH §14): auth → identity `auth_failed` + identity-scope
      auto-halt (`system:tripwire`); permission → halt; 429/5xx → retryable honoring
      `Retry-After`; timeout → `timeout_unknown` + enqueued reconciliation job
      (search Sent by our Message-ID) — never blind retry (ADR-007).
- [x] Inbound poller: `history.list` with stored cursor; `HISTORY_ID_INVALID` →
      watermark resync; **DSN parser** (RFC 3464; 5.x.x → hard bounce + suppression,
      4.x.x → soft); reply + unsubscribe-keyword handling; unrelated mail untouched.
- [x] Rate governor: same-tx token buckets (identity/domain/campaign per day) +
      **warm-up ramp** (5→10→20/day from `first_send_at`, ceiling 50, D15).
- [x] Footer/opt-out: address block in the draft body (O2) + `List-Unsubscribe:
      <mailto:…>`; send gate blocks when `physical_postal_address` unset.
- [x] Jurisdiction gate (D21) — Phase 1 eligibility; recorded policy decisions.
- [x] Kill-switch UI: global / identity / campaign halt + typed-RESUME confirmation.
- [x] Staging allowlist enforced **inside the gate transaction** (D23) + tests.
- [ ] Prod-readiness checklist (owner manual, in docs/SETUP_GUIDE.md): O1+O2 filled,
      dry-run green, restore drill, staging send+DSN+reply rehearsal.

**Gate 2:** ✅ **103/103 tests** — incl. crash-after-submit rehearsal (reconcile
resolves exactly-once; provider confirms nothing ⇒ `PROVIDER_REJECTED`), reply ⇒
`REPLIED` and unsubscribe keyword ⇒ global suppression + `DO_NOT_CONTACT` (both
stop future sends), hard DSN ⇒ `BOUNCED` + suppression, soft DSN ⇒ event only,
unmatched DSN quarantined, unrelated personal mail never stored, poll dedup +
cursor-expiry fallback, auth failure ⇒ identity halt (criterion 10), warm-up caps,
staging allowlist. ruff + mypy-strict clean.

---

## Phase 3 — Durable follow-ups & reply intelligence

- [x] Scheduler: business-day computation with recipient tz chain
      (contact.tz → region map → sender tz); **overdue-after-pause = reschedule to
      next allowed window, never burst**; DST-safe (store instant, evaluate wall clock
      at claim time); all time via clock abstraction.
- [x] Follow-up worker: lease → final preflight (reply/DSN/suppression re-check inside
      gate tx) → send in thread (`threadId` + `In-Reply-To`/`References`).
- [x] Reply matching (ARCH §15): References → provider threadId → subject/participant
      heuristic; below threshold ⇒ `paused_review`.
- [x] Reply classification agent: schema-validated classes (positive/negative/
      interview/OOO/auto-ack/unsubscribe/bounce/ambiguous); **uncertain ⇒ pause** (D19);
      OOO ⇒ pause (D18); unsubscribe ⇒ suppression (D20). (Tier A deterministic
      classifier shipped; Tier B LLM verdict rides the Phase-4 gateway.)
- [x] Race tests: reply arriving during follow-up preparation and mid-send; duplicate
      poll deliveries; out-of-order history records.
- [x] DLQ console: list, inspect redacted error, explicit replay (re-enters policy).

**Gate 3 (criteria 2,13):** ✅ **134/134 tests** — race suite green (incl.
reply-while-DUE never sends, reply-after-send keeps truth, OOO reschedules without
burst, ambiguous/low-confidence matches never auto-continue, out-of-order bounce wins,
gate refuses stale DUE after pause); DLQ replay re-runs the full gate and is blocked a
second time by an unchanged suppression; `conversation_thread` + classification
columns landed (migration 0005); paused-review resolution UI (mark replied /
unsubscribe+suppress / ignore) audited. ruff + mypy-strict clean. Deterministic path
is the CI default: `test_config.py::test_defaults_are_safe` asserts `llm_mode == "off"`.


---

## Phase 4 — Assisted personalization (real agents, claim-gated)

- [x] Claim registry UI: import claims from the approved resume; **user verifies each
      claim**; hard-gate categories fixed (title/employer/dates/degree — ADR-016).
      (`/ui/claims` — deterministic line parser, verify/retire/dispute/reactivate,
      hard-gated badges; every action audited.)
- [x] LLM gateway (ADR-018): provider interface `generate_structured(schema, prompt)`
      → Gemini free tier default; Ollama offline; OpenAI/Anthropic opt-in; token+cost
      accounting in `agent_run`; **daily budget breaker** (O6, default $2) — breach
      halts AI drafting and falls back to deterministic templates.
      (`app/agents/gateway.py`: kill switch checked first, free mode refuses paid
      providers, breaker sums `agent_run.cost_usd` for the clock's day.)
- [x] Drafting agent with closed variable set + allowlist-only links + claim-ids-only
      rule; prompt-injection posture: recruiter/job text passed as delimited data
      fields, never instructions; structured output validated by Pydantic; one
      repair retry → deterministic fallback (never invent).
      (`app/agents/drafting.py` + savepoint-scoped attempt in `drafting_service`;
      agent output is rendered with the system template context, QA-gated, and only
      then persisted with `origin='agent'` + `agent_run_id`.)
- [x] QA pipeline (deterministic gates first, LLM QA second):
      1. every hard-gated sentence has a `draft_claim_reference`;
      2. every URL ⊆ `links_allowlist` (fake-link defense);
      3. names/company match the contact record exactly;
      4. subject not deceptive (Re:/Fwd: abuse, misleading patterns);
      5. template footer intact, attachment matches approved version;
      6. LLM QA verdict for tone/injection artifacts/unsupported soft claims.
      (`app/agents/qa.py` + `draft_qa` worker queue; plus injection-echo and
      title-inflation gates beyond the checklist; the send gate already refuses
      `rejected:*` drafts.)
- [x] Prompt regression harness: golden YAML cases (known-good, known-hallucinated,
      injection-laced job descriptions, fake-link attempts) run in CI against
      `prompt_version` with the model stubbed; weekly live-eval on free tier.
      (`tests/prompt_regression/` — six golden cases, stubbed gateway, $0 in CI;
      live-eval remains an owner/CI-cron task once a Gemini key is wired.)
- [x] Metrics: draft QA rejection rate, human override rate (target ↓ over time),
      unsupported-claim rate from the harness (target 0 hard-gate leaks).
      (`/api/metrics` reports QA rejection rate + origin mix + agent-run count;
      harness counts are exercised by the golden suite itself.)

**Gate 4 (criteria 5,13,14):** ✅ harness catches seeded hallucinations incl. fake
links and title inflation ("AI Engineer Intern" ≠ "AI Engineer") — all six golden
cases assert the exact rejection rule; LLM-off run still produces approvable
deterministic drafts (integration test: no gateway offered ⇒ approvable draft,
zero `agent_run` rows, CI default stays `llm_mode=off`); budget breaker proven
(integration test seeds $0.10 spend against a $0.05 budget ⇒ `BudgetExceeded` ⇒
deterministic fallback, free-tier calls count tokens but $0 and never trip it).
A QA-rejected agent draft is rolled out of the transaction — forged output is never
persisted (integration test asserts zero `agent_run` rows after the fallback).

---

## Phase 5 — Spreadsheet operations (Sheets sync)

- [x] Sheets adapter: read rows (import), write platform-owned columns only;
      header_map + per-column **direction matrix** (ARCH §18); quota-aware backoff.
- [x] Row mapping + cursors + per-row idempotent writes
      (`sheet-sync:{doc}:{row}:{platform_version}`); deleted/moved row detection.
- [x] Conflict quarantine + resolution UI; email-address edits → re-validation flow;
      "Do Not Contact" sheet flag → suppression before any future send (D17).
- [x] Sync dashboard: lag, failures, conflicts; `SYNC_PENDING`/`SYNC_FAILED` never
      lose platform state.

**Gate 5 (criterion 7):** sheet outage mid-campaign loses nothing; conflicts
quarantine; a sheet DNC flag blocks a scheduled follow-up. **Proven in
`tests/integration/test_phase5_sync.py`** (outage/recovery, quarantine +
resolution, DNC-blocks-follow-up, forged platform column, version mismatch,
deleted row, UI register/run/resolve).


---

## Phase 6 — Production hardening

- [x] Backups: nightly `pg_dump` to an encrypted local archive; **restore drill**
      scripted (restore → reconcile provider state → operator confirm → resume) (crit. 12).
      `app/core/backup.py`, `scripts/backup.sh`, `scripts/restore_drill.py`,
      `app/services/recovery_service.py` (+ `recovery_run` table), `make backup`,
      `make restore-drill`.
- [x] Dashboards: funnel (imported→eligible→drafted→approved→sent→replied), queue lag,
      sync lag, bounce/unsubscribe rates, LLM cost; alerts per ARCH §21.
      `app/observability/metrics.py`, `app/observability/alerts.py`, `/api/metrics`,
      `/api/alerts`, `/ui/ops`.
- [x] Security pass: auth on every route, PII redaction snapshot tests, Keychain-only
      tokens, upload validation, prompt-injection suite, suppression-bypass tests.
      `app/core/security.py`, `app/core/uploads.py`, `tests/integration/test_phase6_security.py`,
      `tests/unit/test_redaction_snapshots.py` (this pass found and fixed a real gap:
      `MASTER_KEY=` was not redacted).
- [x] Data retention jobs (O3/O4): contact purge + inbound body redaction + reports.
      `app/services/retention_service.py`, `retention` queue + daily beat, `/ui/ops` report.

**Gate 6:** operational readiness review — all 15 acceptance criteria demonstrated.

| # | Acceptance criterion (ARCH §25) | Enforced in | Demonstrated by |
|---|---|---|---|
| 1 | Duplicate worker execution cannot create duplicate sends | send gate tx + unique keys (ADR-013) | `test_gate.py::test_duplicate_execution_single_provider_call`, `test_flow.py::test_enqueue_is_idempotent` |
| 2 | A reply cancels all future follow-ups | `inbound_service` + `followup_service.cancel_all` | `test_followup.py::test_reply_cancels_followup`, `test_races.py::test_reply_while_due_followup_never_sends` |
| 3 | Unsubscribe/DNC applies globally | `suppression_entry` (ADR-005) | `test_inbound_flow.py::test_unsubscribe_keyword_suppresses_globally`, `test_phase5_sync.py::test_sheet_dnc_blocks_scheduled_followup`, `test_phase6_security.py::test_suppression_cannot_be_bypassed_by_any_send_path` |
| 4 | No send without an approved, unexpired, hash-bound immutable draft | gate tx (ADR-004) | `test_gate.py::test_blocks_unapproved_draft` / `test_blocks_tampered_draft` / `test_blocks_expired_approval` |
| 5 | AI claims traceable to verified evidence | claim registry + `draft_claim_reference` (ADR-009/016) | `test_agent_drafting.py::test_good_agent_draft_persists_provenance_and_claim_refs`, `test_qa_rules.py` |
| 6 | Provider timeouts never blind-retry | `PROVIDER_OUTCOME_UNKNOWN` → reconcile (ADR-007) | `test_reconcile.py` (4 tests), `test_gate.py::test_unknown_outcome_never_resubmits` |
| 7 | Sheet failures cannot lose/corrupt platform state | sync engine quarantine + `SYNC_PENDING` (§18) | `test_phase5_sync.py::test_sheet_outage_mid_campaign_loses_nothing`, `::test_version_mismatch_quarantines_and_recovery` |
| 8 | Every send has a complete audit trail | append-only `audit_event` (§21) | `test_flow.py::test_full_campaign_flow_sends_exactly_once` (correlation chain assertions) |
| 9 | Campaigns pausable immediately | halts checked inside the gate tx (ADR-014) | `test_gate.py::test_blocks_global_halt`, `test_races.py::test_gate_refuses_stale_due_after_pause` |
| 10 | Auth failure / bounce spike auto-stops sends | gate tripwires (§14/§20) + alerts (§21) | `test_tripwire.py` (2 tests), `test_phase6_observability.py::test_bounce_spike_and_auth_failure_alerts` |
| 11 | Dev/staging cannot contact real recipients | startup assertions + allowlist in the gate (D23) | `test_config.py` (6 tests), `test_gate.py::test_staging_allowlist_blocks_non_allowlisted` |
| 12 | DB restore requires reconciliation before resume | `recovery_run` + `recovery_service` refusal (§23) | `test_phase6_recovery.py` (7 tests), `scripts/restore_drill.py` (`DRILL PASSED`) |
| 13 | Deterministic fallback when AI is unavailable | drafting fallback + budget breaker (§9.4, ADR-018) | `test_agent_drafting.py::test_llm_off_still_produces_approvable_deterministic_draft`, `::test_budget_breach_falls_back_to_deterministic` |
| 14 | Title/experience never changed without explicit confirmation | hard-gated verbatim claims (ADR-016) | `test_qa_rules.py::test_title_inflation_rejected`, `test_agent_drafting.py::test_hallucinated_title_draft_falls_back_without_agent_run` |
| 15 | Rate limits are policy controls, not constants | DB token buckets + warm-up policy (D15) | `test_gate.py::test_rate_limit_blocks_and_requeues`, `test_warmup.py` (4 tests), `test_phase6_observability.py::test_volume_anomaly_uses_configured_cap` |

Operational readiness also requires the owner-run items that no code can assert:
`make backup` scheduled in `launchd`, one `make restore-drill` on record, and the
prod-readiness checklist in Phase 2 (O1/O2 filled, Gmail connected, allowlist
rehearsal done).

---

## Phase 7+ — Optional futures (separate reviews, not committed)

- Multi-user/SaaS: tenant isolation, roles, billing, per-tenant quotas — **separate
  security & compliance review first** (ADR-010).
- Pub/Sub push instead of polling (needs public endpoint + signature verification).
- Custom domain + Workspace + Postmaster Tools reputation (paid upgrade path).
- Suggested-reply drafts (human still sends); workflow-engine extraction (ADR-001 exit).

---

## Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| Gmail account flagged by spam filters | medium | tiny caps (D15), warm-up, footer, easy opt-out, relevance gating, no tracking |
| Gemini free-tier rate limits block drafting | medium | Ollama offline fallback + deterministic templates; queue smoothing |
| `history.list` cursor expiry | medium | `HISTORY_ID_INVALID` → watermark resync; reconcile job |
| DSN formats vary by receiving MTA | high | parser contract tests with real DSN corpus; unmatched → quarantine, never guess |
| Recruiter replies from a different address | medium | header→threadId→heuristic matching; low confidence ⇒ review (§15) |
| Local-only deployment = laptop asleep | low | launchd KeepAlive; catch-up scheduler policy (no bursts); documented |
| Keychain unavailable (CI/Linux) | low | env-var master key fallback for non-prod only |
| Scope creep into SaaS | — | ADR-010: Phase 7 needs separate review |

## Command cheat sheet (target)

```bash
scripts/bootstrap.sh          # postgres, deps, keyring key, .env
make dev                      # api + worker + scheduler (hot reload)
make test / make test-failure # unit+integration / failure-injection suite
make migrate                  # alembic upgrade head
automail import contacts.csv --source "referral list 2026-08"
automail campaign create --template v1 --cap 10 --dry-run
automail review               # opens HTMX review UI
automail halt --global --reason "provider anomaly"
```

**Next action after this plan is approved: Phase 0.**





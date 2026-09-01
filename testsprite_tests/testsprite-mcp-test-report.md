## 1️⃣ Document Metadata

- **Project:** AutoMail
- **Test date:** 2026-09-01
- **Test system:** TestSprite MCP, frontend codebase scope
- **Target:** Next.js production server on `http://localhost:3000` with FastAPI on `http://localhost:8000`
- **Environment:** Fresh local PostgreSQL database, migrated and seeded; external LLM, live Gmail sending, and live Google OAuth excluded
- **Generated plan:** 45 cases; TestSprite production-mode cap selected 30 high-priority cases for this run
- **Result:** 13 passed, 4 failed, 13 blocked
- **Raw evidence:** [raw_report.md](./tmp/raw_report.md), [test_results.json](./tmp/test_results.json), and [frontend test plan](./testsprite_frontend_test_plan.json)

## 2️⃣ Requirement Validation Summary

### Campaign lifecycle

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC001 Create a campaign](./TC001_Create_a_campaign_from_the_campaigns_list.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/522f7abc-a3e1-45be-ae1b-70f5f585c0cb)) | ✅ Passed | TestSprite imported a contact, created a campaign, and verified the selected member in campaign detail. |
| [TC007 Create a sealed batch](./TC007_Create_a_sealed_batch_from_selected_contacts.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/5af4724b-ae1b-44bf-9331-74757edde4ba)) | ⛔ Blocked | This isolated agent observed no campaign or contacts. The shared concurrent environment did not guarantee the prerequisites created by other cases. |
| [TC010 Start preparation](./TC010_Start_a_campaign_preparation_operation.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/05ae3c48-f093-4a0f-9d88-2975bb6271fb)) | ✅ Passed | A campaign operation was started and persisted from campaign detail. |
| [TC013 Open outreach audit](./TC013_Open_an_outreach_audit_chain_from_a_campaign.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/b95e4ffc-f500-425e-ac0c-dd6da9917f2b)) | ⛔ Blocked | The case had no deterministic campaign/outreach fixture and could not reach an audit record. |

### Contact intake

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC002 Paste-row import](./TC002_Import_contacts_from_pasted_rows_and_review_intake_results.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/71115ac3-e66f-458a-85ab-696188a27667)) | ✅ Passed | Pasted contact rows were parsed and the intake summary was displayed. |
| [TC004 Spreadsheet import](./TC004_Import_contacts_from_a_spreadsheet_file_and_review_intake_results.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/c3d37d31-ffb4-4e7e-934f-4ff199bb771e)) | ⛔ Blocked | TestSprite did not provide a browser-accessible CSV/XLSX fixture, so upload behavior was not exercised. |

### Safety controls

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC003 Set sending halt](./TC003_Set_a_scoped_or_global_sending_halt.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/990363e0-0366-4482-884d-4cf49ae5f02c)) | ✅ Passed | The halt action and recorded reason were visible in the UI. |
| [TC009 Resume sending](./TC009_Resume_sending_after_a_halt.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/631b051c-af6f-4d2c-a8ce-8c8f008d25f5)) | ✅ Passed | Sending resumed and the active state was displayed. |
| [TC017 Resolve paused thread](./TC017_Resolve_a_paused_thread.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/ab6e3ce3-1caf-4d11-81b1-902ee0fa7ecb)) | ⛔ Blocked | No paused-thread fixture existed and the UI intentionally does not synthesize inbound incidents. |
| [TC018 Replay dead letter](./TC018_Replay_a_dead_letter_item.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/4e7601a5-fa05-41d7-928b-e056bd6c86d4)) | ⛔ Blocked | No dead-letter fixture existed, so the replay control was unavailable. |

### Dashboard navigation and status

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC005 Dashboard to controls](./TC005_Navigate_from_dashboard_to_safety_controls.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/cd8148b8-551f-4224-ab8e-3e4670414b1e)) | ✅ Passed | Dashboard status rendered and navigation reached Safety Controls. |
| [TC011 Dashboard to import](./TC011_Navigate_from_dashboard_to_import_queue.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/845ad373-18fd-42b6-94e8-7646aa2075ff)) | ✅ Passed | Navigation reached the contact intake page. |
| [TC014 Dashboard to campaigns](./TC014_Navigate_from_dashboard_to_campaigns_list.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/00131d81-f445-4047-9eb4-baafe4bb41c9)) | ✅ Passed | Campaign navigation and campaign-page routing were verified. |
| [TC019 Dashboard to drafts](./TC019_Navigate_from_dashboard_to_drafts_queue.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/53393e4b-5fce-4f40-ab99-2e19171ec0fa)) | ✅ Passed | Navigation reached the review queue. |

### Draft review

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC008 Approve draft](./TC008_Approve_a_draft_and_record_the_decision.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/7dd41797-46ac-461d-8a37-d63f2e4d93d6)) | ❌ Failed | The generated flow clicked a campaign lifecycle approval while the campaign was `DRAFT`; it did not reach the draft-detail `Approve Draft` action. This is a test setup/locator mismatch, not a confirmed draft-approval defect. |
| [TC012 Reject draft](./TC012_Reject_a_draft_with_a_reason_and_record_the_decision.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/d9926673-ec85-4f04-8740-ef07a2baf121)) | ⛔ Blocked | No deterministic pending-draft fixture was available to this case. |
| [TC025 Open queued draft](./TC025_View_queued_drafts_and_open_a_draft_for_review.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/c54f52e0-39dc-40bf-9b21-3a7ca880de9d)) | ✅ Passed | A queued draft was found and opened for review, showing that shared concurrent state made draft availability nondeterministic across cases. |

### Claim governance

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC020 Verify claim](./TC020_Verify_a_claim_and_see_the_status_update.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/8a5a3dc5-17e0-4796-bfdc-5e3381179d1a)) | ✅ Passed | Claim verification persisted and the UI status updated. |
| [TC024 Reject claim](./TC024_Reject_a_claim_and_see_the_status_update.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/ee3eaf5a-f662-48bf-9ac9-f34490e90094)) | ✅ Passed | Claim rejection persisted and the UI status updated. |
| [TC027 Open claim for review](./TC027_View_claim_statuses_and_open_a_claim_for_review.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/3634eff9-999b-4003-8de4-8d1bb5e44679)) | ⛔ Blocked | The generated test searched the draft Review Queue rather than the `/claims` route, so it did not exercise the intended claim list. |

### Document synchronization

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC015 Register document](./TC015_Register_a_document_for_synchronization.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/435763b0-c5bd-4d4a-9ec2-410f03bbbbcf)) | ❌ Failed | TestSprite reported no registration control, but the rendered source contains a `Register a sheet` card and `Register document` button. This is an automation/discoverability mismatch requiring a targeted rerun, not evidence that the feature is absent. |
| [TC021 Run synchronization](./TC021_Run_synchronization_for_a_registered_document.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/3a32b0cd-bbe5-4b08-8efa-003a088160a1)) | ✅ Passed | Sync was queued for the seeded document and the UI acknowledged it. |
| [TC022 Resolve conflict](./TC022_Resolve_a_synchronization_conflict.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/c195017f-e2ad-4431-8cfa-563db739b593)) | ⛔ Blocked | No quarantined-conflict fixture existed; live Sheets access was intentionally disabled. |

### Outreach audit chain

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC006 View audit from campaign](./TC006_View_the_audit_chain_for_an_outreach_record_from_a_campaign.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/aef04a92-77d6-43bb-b97a-9ef0783101a2)) | ⛔ Blocked | No deterministic outreach fixture was available. |
| [TC016 Review outreach details](./TC016_Review_outreach_state_details_on_the_audit_page.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/c2e28d30-b597-42b4-bc91-e4e5deb3d4b9)) | ❌ Failed | The generated test navigated to `/outreach/1`; the backend correctly rejected `1` as an invalid UUID, and the Next.js error boundary displayed a minified error. This does not validate a real outreach record and is not a confirmed audit-page defect. |
| [TC023 Inspect approval evidence](./TC023_Inspect_approval_evidence_in_the_audit_chain.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/96a12c1d-3e9d-45c2-af6a-47f91e8851ad)) | ⛔ Blocked | Reused the invalid outreach route and could not inspect real approval evidence. |
| [TC028 Inspect delivery events](./TC028_Inspect_provider_delivery_events_in_the_audit_chain.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/7eb912bd-7dca-4370-93ed-d70195b29872)) | ⛔ Blocked | Reused `/outreach/1`; no valid audit record was supplied. |

### Integration and sending settings

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC026 Create sending identity](./TC026_Create_a_sending_identity.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/2690ec52-a495-4a84-8ff4-4e8a234fe5db)) | ❌ Failed | Identity creation succeeded. The new unverified identity was intentionally excluded from campaign selection because only identities with `health == "healthy"` are eligible. The test expectation conflicts with the sender-safety contract; this is not a confirmed product defect. |

### Operational recovery and retention

| Test | Status | Analysis / findings |
|---|---:|---|
| [TC029 Reconcile recovery](./TC029_Reconcile_a_recovery_run.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/554065f1-0ec8-469f-8d04-db71ac571f68)) | ⛔ Blocked | A recovery run is created by a database restore; no restore fixture was authorized or provided to the browser test. |
| [TC030 Confirm recovery](./TC030_Confirm_a_recovery_run.py) ([result](https://www.testsprite.com/dashboard/mcp/tests/a5573c4e-4e8d-52be-b378-63f9e9d0e22b/test/c9342058-7f98-4296-aa5e-1e8b2b225969)) | ⛔ Blocked | No open recovery run existed, so confirmation could not be tested. |

## 3️⃣ Coverage & Matching Metrics

| Requirement | Total | Passed | Failed | Blocked | Pass rate |
|---|---:|---:|---:|---:|---:|
| Campaign lifecycle | 4 | 2 | 0 | 2 | 50.0% |
| Contact intake | 2 | 1 | 0 | 1 | 50.0% |
| Safety controls | 4 | 2 | 0 | 2 | 50.0% |
| Dashboard navigation and status | 4 | 4 | 0 | 0 | 100.0% |
| Draft review | 3 | 1 | 1 | 1 | 33.3% |
| Claim governance | 3 | 2 | 0 | 1 | 66.7% |
| Document synchronization | 3 | 1 | 1 | 1 | 33.3% |
| Outreach audit chain | 4 | 0 | 1 | 3 | 0.0% |
| Integration and sending settings | 1 | 0 | 1 | 0 | 0.0% |
| Operational recovery and retention | 2 | 0 | 0 | 2 | 0.0% |
| **Total** | **30** | **13** | **4** | **13** | **43.3%** |

- **Executed outcome rate:** 17/30 cases produced pass/fail outcomes; 13/30 were blocked by missing or incorrect prerequisites.
- **Pass rate among non-blocked cases:** 13/17 = 76.5%.
- **Requirement matching:** All 30 cases were classified under one of the 10 requirements in the generated frontend plan.
- **Confirmed product defects from this run:** 0. The four nominal failures require corrected fixtures/steps before any can be treated as a code defect.
- **Unvalidated generated plan:** TestSprite generated 45 cases, but production mode capped execution at 30; TC031–TC045 were not run.

## 4️⃣ Key Gaps / Risks

1. **Test isolation is insufficient.** TestSprite ran browser agents against one mutable database. Contradictory outcomes, such as TC012 finding no drafts while TC025 opened one, show cross-case state and timing affected results.
2. **Thirteen cases lacked deterministic fixtures.** File upload, pending drafts, outreach audit records, paused threads, dead letters, sync conflicts, and recovery runs need explicit per-test setup and teardown.
3. **Generated steps misunderstood domain gates.** TC008 targeted campaign approval instead of draft approval, TC026 expected an unverified sender to be campaign-selectable, and TC027 searched the draft queue for claims.
4. **Invalid dynamic-route data produced misleading UI failures.** TC016, TC023, and TC028 used `/outreach/1` even though the route requires a UUID. A valid outreach fixture is required before judging audit-chain rendering.
5. **The sync registration failure conflicts with source evidence.** The `Register a sheet` form exists. A focused browser rerun should use stable labels (`Spreadsheet file ID`, `Register document`) before opening a UI defect.
6. **Blocked is not failed.** The 43.3% overall pass rate is dominated by unavailable prerequisites; it must not be presented as a 56.7% product failure rate.
7. **Live-provider behavior remains outside scope.** Gmail/Sheets OAuth, actual email delivery, and live LLM behavior were intentionally disabled and remain unvalidated.
8. **Fifteen lower-priority generated cases were not executed.** TC031–TC045 require a separate targeted run if full 45-case coverage is desired.

## 5️⃣ Remediation follow-up (2026-09-01)

The original TestSprite export above is preserved as historical evidence. Its
blocked/failed statuses were caused by missing fixtures, invalid route data,
domain-gate misunderstandings, and shared mutable state. A maintained,
deterministic regression suite now covers the affected scenarios:

- `web/e2e/testsprite-report.spec.ts`: **18 passed** in Chromium, serially,
  with console and page-error assertions.
- `scripts/seed_testsprite.py`: seeds only a local `automail_e2e` database and
  refuses any other database target.
- `make test-e2e`: repeatable command for the browser suite.

Two product gaps found during the focused rerun were fixed: the outreach audit
API/UI now exposes provider delivery events, and the recovery UI reveals the
confirmation form after all mechanical reconciliation steps are complete while
the run remains `pending`. Invalid outreach IDs now render the Not Found page
instead of a React error boundary.

Final verification: **358 backend tests passed, 1 skipped; Ruff and mypy clean;
frontend ESLint and production webpack build clean; 18/18 maintained browser
regressions passed.** Gmail/Sheets OAuth, live email delivery, live LLM calls,
and TC031–TC045 remain explicitly outside this local deterministic gate.

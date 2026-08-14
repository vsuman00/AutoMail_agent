# Product Decisions

Decisions locked by the owner on 2026-08-14. Changing a *Locked* decision requires
editing this file and, where relevant, the affected ADRs.

## Locked decisions

| # | Decision | Locked value | Rationale |
|---|---|---|---|
| D1 | Product shape | Single-user personal tool first | Test every feature on the owner's own job search before any multi-user work (Phase 7+, separate security review) |
| D2 | Language / framework | Python 3.12+ with FastAPI | Owner's choice; strong typing, async, large email/AI ecosystem |
| D3 | Database | PostgreSQL 16 in **Docker** (`docker compose up -d db`; owner-chosen over Homebrew) | Relational integrity, transactional outbox, `SKIP LOCKED` job queue; free |
| D4 | Queue | Postgres job table (`FOR UPDATE SKIP LOCKED`) | No Redis/RabbitMQ/Kafka at this scale; free; one less failure domain |
| D5 | Email provider | Gmail API, consumer `@gmail.com` mailbox | Free; native threading + inbound access; Google manages SPF/DKIM/DMARC for gmail.com so **no DNS work is required** |
| D6 | Inbound events | Polling via `history.list`; no public webhook endpoint | Free, no tunnel/NAT exposure, no signature-forgery surface; Pub/Sub push is a documented later option (ADR-011) |
| D7 | Delivery tracking | DSN parsing + `ASSUMED_DELIVERED` inference | Mailbox APIs expose no delivery webhooks (ADR-011) |
| D8 | LLM usage | Pluggable gateway; **Gemini free tier default**; Ollama fully-offline option; OpenAI/Anthropic as paid opt-in | Only permitted spend is LLM API, and even that has a hard daily budget breaker (ADR-018) |
| D9 | Infrastructure budget | **$0** — local Postgres, local encrypted file storage, macOS Keychain secrets | Owner constraint: everything free except optional LLM spend |
| D10 | Draft approval | Human approval required for **every** draft in MVP | Core safety invariant (ADR-004) |
| D11 | Follow-ups | 1 follow-up by default, 2 max, conditional on no reply | Recipient experience + compliance |
| D12 | Tracking | No open pixels, no click tracking by default | Privacy + deliverability; replies/bounces/opt-outs are the real signals |
| D13 | Resume delivery | Attach the approved resume PDF version; no links by default | Privacy, security, delivery reliability |
| D14 | Web research | No autonomous web research in MVP | Scraping/privacy/prompt-injection risk |
| D15 | Sending caps | Warm-up ramp: week 1 → 5/day, week 2 → 10/day, week 3+ → 20/day; hard default ceiling 50/day, manual expansion only | Reputation protection for a personal mailbox (consumer Gmail hard limit ~500/day) |
| D16 | Spreadsheet | Google Sheets API (free) + CSV/XLSX import; DB is source of truth | Sheet is an import/export/dashboard surface only |
| D17 | Sheet edit authority | Only configured columns may change platform state; email edits trigger re-validation, never silent overwrite | Prevents data races (see ARCHITECTURE §18) |
| D18 | Out-of-office reply | Pause outreach for that recipient, route to review | Avoids mistimed automation |
| D19 | Ambiguous reply | Pause all future actions for that thread, require human review | Conservative default |
| D20 | Unsubscribe mechanism | Reply-keyword detection (STOP/unsubscribe) + `List-Unsubscribe: <mailto:>` header | Under Google's bulk-sender threshold, one-click HTTPS is not required and would need a public endpoint (rejected for MVP, D6) |
| D21 | Recipient jurisdictions | Explicit allowlist required before production sending; default-deny for unlisted regions | Jurisdiction policy matrix (`jurisdiction_policy` table) |
| D22 | Email verification | Free only: syntax + Unicode normalization + disposable-domain blocklist + DNS MX check. No paid verification vendors, no SMTP probing | Cost constraint; SMTP probing is unreliable and privacy-hostile |
| D23 | Environments | dev (fake provider only) → staging (allowlisted test inboxes) → prod (real sending off by default until checks pass) | Acceptance criterion: dev/staging can never contact real recipients |

## Remaining open decisions

| # | Decision | Status | Default if unresolved |
|---|---|---|---|
| O1 | Initial jurisdiction allowlist contents | Owner to define before Phase 2 production sends | Empty = nothing sends |
| O2 | Sender postal address shown in footer | Owner must supply a real address (CAN-SPAM) | Campaign approval blocked until set |
| O3 | Contact data retention period | Needs privacy review; proposal: purge non-engaged contacts after 12 months | 12 months, suppression hash retained |
| O4 | Raw inbound payload retention | Proposal: 90 days then redact body | 90 days |
| O5 | Resume file format(s) | PDF only? DOCX? | PDF only |
| O6 | Daily LLM budget cap | Set before Phase 4 | $2/day hard breaker; free tier preferred |

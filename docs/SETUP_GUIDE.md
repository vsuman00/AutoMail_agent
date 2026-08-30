# Setup Guide — current community/local baseline

> **Scope:** This guide describes the current pre-1.0 local development/personal
> profile. It is not an enterprise production deployment guide. `make dev`, inline
> jobs, one API token, macOS Keychain, local blob storage and the development Compose
> database do not satisfy the target in [OPERATIONS.md](OPERATIONS.md). Capability
> status is tracked in [ENTERPRISE_READINESS.md](ENTERPRISE_READINESS.md).

The local profile can be run with free components. `scripts/bootstrap.sh` performs the
automated setup; this guide covers accounts and keys only the operator can create.

## 1. Google Cloud project (Gmail + Sheets APIs)

1. Go to <https://console.cloud.google.com> → create project `automail` (free, no billing).
2. **APIs & Services → Library** → enable **Gmail API** and **Google Sheets API**.
3. **APIs & Services → OAuth consent screen**:
   - User type: **External** → app name `AutoMail`, your email as support/dev contact.
   - Scopes: add `gmail.send`, `gmail.readonly`, `spreadsheets` (least privilege, ADR-011).
   - Publishing status stays **Testing**; add **yourself as the only test user**.
4. **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app** (loopback redirects need no registration).
   - Download the JSON → save as `secrets/google_oauth_client.json`
     (the `secrets/` dir is git-ignored; never commit it).
5. Start the app (`make dev`) and open **Settings → Sending Identities**. Add the
   email, display name, and physical postal address that campaigns should use. Then
   open **Settings → Integrations**
   (`/ui/settings`, or `/settings` in the web UI). Click **Connect / Change
   Gmail** and **Connect / Change Sheets account** — each opens a fresh Google
   consent and the refresh token lands in the macOS Keychain automatically;
   `provider_connection` stores only the Keychain item name. Then paste your
   contacts sheet link into **Attach your sheet link** to register it for sync.
   Verification is live (`Verify Gmail` / `Verify sheet`), no worker required.

The selected Gmail account and Sending Identity email must match. Changing or adding
an identity does not grant Gmail permission by itself; reconnect Gmail with that same
account before sending. The send gate fails closed when they differ.

> No DNS/SPF/DKIM/DMARC work: you send from your `@gmail.com`, Google owns its
> authentication (DECISIONS D5).

## 2. LLM key — optional, free tier (ADR-018)

- **Gemini free tier (default):** <https://aistudio.google.com> → *Get API key* →
  put it in `.env` as `AUTOMAIL_GEMINI_API_KEY=…` and set `AUTOMAIL_LLM_MODE=free`.
- **Fully offline ($0 forever):** `brew install ollama && ollama pull llama3.1:8b`.
- **Paid opt-in:** set `AUTOMAIL_LLM_MODE=paid`; the hard budget breaker
  (`AUTOMAIL_LLM_DAILY_BUDGET_USD`, default $2) always applies.
- `AUTOMAIL_LLM_MODE=off` (the default) runs the platform fully deterministically.

## 3. Fill the two blocking decisions (DECISIONS.md)

- **O1 jurisdiction allowlist:** which countries your recruiters are in — record the
  owner decision in `docs/DECISIONS.md` and configure the current policy seed/path.
  Empty = nothing sends.
- **O2 sender postal address:** a real postal address for the CAN-SPAM footer.
  The send gate hard-blocks without it.

## 4. Daily operation

```bash
make bootstrap   # once: venv, deps, Docker Postgres, keychain key, migrations
make dev         # db + API with hot reload  → http://localhost:8000/api/healthz
make worker      # all queues incl. sheet_sync + retention
make test        # full suite
make lint typecheck
make clean-data CONFIRM=CLEAN-LOCAL-DATA  # local automail_dev only; permanent
make db-down     # stop Postgres (data persists in the docker volume)
```

Runtime correctness (Phase 3) is now partially in place: the worker writes
liveness/readiness heartbeats, reclaims leases left by crashed workers, shuts down
gracefully on SIGINT/SIGTERM, and bootstraps durable recurring beats. The beats
(`inbound_poll`, `provider_reconcile`, `sheet_sync`, `retention_sweep`) are seeded
**paused** — activating reply/follow-up automation is an explicit operator decision:

```bash
.venv/bin/python -m app.workers.recurring --enable inbound_poll,provider_reconcile
```

Do not rely on unattended follow-up/reply automation until you have enabled the
relevant beats AND the remaining runtime gates (alert surface, production rehearsal)
in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) pass. Development inline execution
is not a production mode.

Operator surfaces: `/ui/ops` (funnel, queue/sync lag, deliverability, LLM cost,
alerts, restore checklist, retention report), `/api/metrics`, `/api/alerts`,
`/ui/controls` (halts + DLQ), `/ui/sync` (sheet conflicts), `/ui/settings`
(connect/change the Gmail + Sheets accounts, attach the contacts sheet link, and
verify either account live — no worker, no CLI).

## 4a. Backups and the restore drill (criterion 12)

```bash
make backup        # pg_dump → gzip → Fernet-encrypted archive in data/backups (keeps 14)
make restore-drill # newest archive → scratch DB → proves resume is blocked pre-reconcile
```

The archive is encrypted with the same master key as field encryption, so it is
useless without the Keychain; `backup.sh` verifies every archive decrypts before
pruning old ones. Schedule it nightly with `launchd` (no cloud, no cost):

```xml
<!-- ~/Library/LaunchAgents/com.automail.backup.plist -->
<plist version="1.0"><dict>
  <key>Label</key><string>com.automail.backup</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>/ABSOLUTE/PATH/AutoMail/scripts/backup.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>3</integer><key>Minute</key><integer>0</integer></dict>
  <key>WorkingDirectory</key><string>/ABSOLUTE/PATH/AutoMail</string>
</dict></plist>
```

`launchctl load ~/Library/LaunchAgents/com.automail.backup.plist`, then run
`make restore-drill` at least once per quarter. **A restore never resumes sending on
its own:** it opens a global halt plus a recovery checklist (provider outcomes,
inbound cursor, sheet cursors, scheduler state) and refuses resume until the
checklist is complete and you confirm it in `/ui/ops`.

## 4b. Retention (O3/O4)

The hourly scheduler beat enqueues one `retention` job per day. Contacts with no
engagement are purged after `AUTOMAIL_RETENTION_CONTACT_DAYS`; contacts that were
campaigned are tombstoned in place so the audit chain survives. Raw inbound
payloads and import rows are redacted after `AUTOMAIL_RETENTION_INBOUND_DAYS`.
Suppression hashes are never deleted — an opt-out survives deletion and re-import.
Run it on demand from `/ui/ops`.

## 5. Where things live

| Thing | Location |
|---|---|
| Database | Docker container `automail-db` (Postgres 16), volume `automail-pgdata` |
| Master encryption key | macOS Keychain item `automail/master-key` (from bootstrap) |
| Control-plane API token | macOS Keychain item `automail/api-token` (env fallback: `AUTOMAIL_API_TOKEN`) |
| Gmail refresh token | macOS Keychain item `automail/gmail-refresh-token` (Settings → Integrations → Connect / Change Gmail) |
| Sheets refresh token | macOS Keychain item `automail/sheets-refresh-token` (Settings → Integrations → Connect / Change Sheets account) |
| Encrypted backups | `data/backups/automail-<UTC>.sql.gz.enc` (0600, git-ignored) |
| Google OAuth client | `secrets/google_oauth_client.json` (git-ignored) |
| Env config | `.env` (git-ignored), template in `.env.example` |
| Resume blobs (later phases) | `data/` (git-ignored, encrypted) |

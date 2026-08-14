# Setup Guide — owner manual steps (Phase 0)

Everything here is **free**. The automated parts are done by `scripts/bootstrap.sh`;
this guide covers the accounts and keys only you can create.

## 1. Google Cloud project (Gmail + Sheets APIs)

1. Go to <https://console.cloud.google.com> → create project `automail` (free, no billing).
2. **APIs & Services → Library** → enable **Gmail API** and **Google Sheets API**.
3. **APIs & Services → OAuth consent screen**:
   - User type: **External** → app name `AutoMail`, your email as support/dev contact.
   - Scopes: add `gmail.send`, `gmail.readonly`, `spreadsheets` (least privilege, ADR-011).
   - Publishing status stays **Testing**; add **yourself as the only test user**.
4. **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Desktop app**.
   - Download the JSON → save as `secrets/google_oauth_client.json`
     (the `secrets/` dir is git-ignored; never commit it).
5. Phase 2 will run the OAuth flow; the refresh token goes to the macOS Keychain —
   `provider_connection` stores only the Keychain item name.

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

- **O1 jurisdiction allowlist:** which countries your recruiters are in — edit
  `docs/DECISIONS.md` and (Phase 1) seed `jurisdiction_policy`. Empty = nothing sends.
- **O2 sender postal address:** a real postal address for the CAN-SPAM footer.
  The send gate hard-blocks without it.

## 4. Daily operation

```bash
make bootstrap   # once: venv, deps, Docker Postgres, keychain key, migrations
make dev         # db + API with hot reload  → http://localhost:8000/api/healthz
make test        # full suite (18 tests at Phase 0)
make lint typecheck
make db-down     # stop Postgres (data persists in the docker volume)
```

## 5. Where things live

| Thing | Location |
|---|---|
| Database | Docker container `automail-db` (Postgres 16), volume `automail-pgdata` |
| Master encryption key | macOS Keychain item `automail/master-key` (from bootstrap) |
| Google OAuth client | `secrets/google_oauth_client.json` (git-ignored) |
| Env config | `.env` (git-ignored), template in `.env.example` |
| Resume blobs (later phases) | `data/` (git-ignored, encrypted) |

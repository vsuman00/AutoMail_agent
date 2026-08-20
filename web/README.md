# AutoMail Web UI (Next.js + Tailwind CSS)

The control-plane UI for AutoMail — a Next.js (App Router, TypeScript) + Tailwind
CSS frontend that drives the FastAPI backend through the JSON API under
`/api/v1` (see `app/api/routes/api_v1*.py`).

The original server-rendered Jinja/HTMX UI still runs side by side — both UIs
call the same services, so behavior and the audit trail are identical.

## Architecture

```
browser  ──►  Next.js (this app, :3000)  ──►  FastAPI (:8000) /api/v1/*
              Server Components +                 same services / gates /
              Server Actions (no client JS        audit trail as the HTML UI
              required for forms)
```

- **Data fetching** happens in Server Components via `src/lib/api.ts`
  (`apiGet`), always fresh (`no-store`).
- **Mutations** are Server Actions (`src/lib/actions.ts`) invoked from plain
  `<form>` elements — they forward JSON to FastAPI, `revalidatePath`, and
  redirect back with `?ok=` / `?error=`.
- **Auth**: the backend token middleware applies to `/api/v1/*`. Set
  `AUTOMAIL_API_TOKEN` in `.env.local` once a token is configured; the header is
  added server-side and never reaches the browser. With no token configured
  (plain dev), requests go through unauthenticated on localhost.

## Run

```bash
# from the repo root — the backend first:
make dev                 # FastAPI on :8000 (db comes up via docker compose)

# then the UI:
cd web
npm install              # first time only
npm run dev              # http://localhost:3000
```

Configuration lives in `web/.env.local`:

| Var                  | Default                 | Purpose                          |
| -------------------- | ----------------------- | -------------------------------- |
| `AUTOMAIL_API_URL`   | `http://127.0.0.1:8000` | FastAPI base URL (server-side)   |
| `AUTOMAIL_API_TOKEN` | empty                   | API token once one is configured |

## Pages

| Route            | Surface                                                        |
| ---------------- | -------------------------------------------------------------- |
| `/`              | Dashboard: counters + firing alerts                            |
| `/import`        | CSV/XLSX contact import with quarantine report                 |
| `/campaigns`     | Campaign list + create                                         |
| `/campaigns/:id` | Lifecycle actions, members, outreach                           |
| `/drafts`        | Human review queue                                             |
| `/drafts/:id`    | Draft detail, claims used, approve/reject                      |
| `/claims`        | Claim registry + deterministic resume import                   |
| `/sync`          | Spreadsheet documents, sync beats, conflict resolution         |
| `/controls`      | Kill switches, identities, paused threads, DLQ replay          |
| `/ops`           | Metrics snapshot, alerts, recovery checklist, retention        |
| `/outreach/:id`  | Full audit chain + send attempts for one outreach              |

# TestSprite report follow-up

The `TC*.py` files are raw TestSprite exports retained as evidence from the
2026-09-01 run. They are generated artifacts, so Ruff excludes them.

The maintained regression suite is
`web/e2e/testsprite-report.spec.ts`. It runs serially against a dedicated local
`automail_e2e` PostgreSQL database populated by `scripts/seed_testsprite.py`.
This removes cross-case state races and provides the spreadsheet, campaign,
draft, outreach, paused-thread, dead-letter, sync-conflict, claim, and recovery
fixtures that were missing from the original report.

Run it from the repository root:

```bash
npx --prefix web playwright install chromium  # one-time machine setup
make test-e2e
```

The seeder refuses to reset any database except local `automail_e2e`.

import { defineConfig, devices } from "@playwright/test";

const databaseUrl =
  "postgresql+asyncpg://automail:automail@127.0.0.1:5432/automail_e2e";
const testMasterKey = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=";
const apiToken = "automail-e2e-token";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  timeout: 30_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: "http://127.0.0.1:3010",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      cwd: "..",
      command:
        ".venv/bin/python scripts/seed_testsprite.py && " +
        ".venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8010",
      url: "http://127.0.0.1:8010/api/healthz",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        AUTOMAIL_ENV: "staging",
        AUTOMAIL_DATABASE_URL: databaseUrl,
        AUTOMAIL_MASTER_KEY: testMasterKey,
        AUTOMAIL_API_TOKEN: apiToken,
        AUTOMAIL_PROVIDER_KIND: "gmail",
        AUTOMAIL_GMAIL_CONFIGURED: "false",
        AUTOMAIL_SHEETS_KIND: "fake",
        AUTOMAIL_SENDING_ENABLED: "false",
        AUTOMAIL_STAGING_ALLOWLIST: '["example.com"]',
        AUTOMAIL_LLM_MODE: "off",
        AUTOMAIL_AUTO_DRAIN_JOBS: "false",
      },
    },
    {
      command: "npm run build && npm run start -- --hostname 127.0.0.1 --port 3010",
      url: "http://127.0.0.1:3010",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        AUTOMAIL_API_URL: "http://127.0.0.1:8010",
        AUTOMAIL_API_TOKEN: apiToken,
        AUTOMAIL_WEB_URL: "http://127.0.0.1:3010",
      },
    },
  ],
});

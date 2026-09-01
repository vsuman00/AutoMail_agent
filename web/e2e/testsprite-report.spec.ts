import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

const ids = {
  batchCampaign: "00000000-0000-4000-8000-000000000020",
  auditCampaign: "00000000-0000-4000-8000-000000000021",
  auditOutreach: "00000000-0000-4000-8000-000000000040",
  approveDraft: "00000000-0000-4000-8000-000000000050",
  rejectDraft: "00000000-0000-4000-8000-000000000051",
};

const browserErrors = new WeakMap<Page, string[]>();

test.beforeEach(async ({ page }) => {
  const errors: string[] = [];
  browserErrors.set(page, errors);
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
});

test.afterEach(async ({ page }) => {
  expect(browserErrors.get(page) ?? []).toEqual([]);
});

test.describe.serial("TestSprite report regressions", () => {
  test("TC004 uploads a checked-in spreadsheet fixture", async ({ page }) => {
    await page.goto("/import");
    await page.getByLabel("Select Spreadsheet (.csv or .xlsx)").setInputFiles(
      path.resolve(process.cwd(), "../testsprite_tests/fixtures/contacts.csv"),
    );
    await page.getByRole("button", { name: "Upload & Validate Sheet" }).click();

    await expect(page.getByText("Validation Summary")).toBeVisible();
    await expect(page.getByText("Total Rows").locator("..")).toContainText("1");
  });

  test("TC006 opens a real outreach audit chain from its campaign", async ({ page }) => {
    await page.goto("/campaigns");
    await page.getByRole("link", { name: "E2E Outreach Audit Campaign" }).click();
    await page.getByRole("link", { name: "chain" }).click();

    await expect(page).toHaveURL(new RegExp(`/outreach/${ids.auditOutreach}$`));
    await expect(page.getByRole("heading", { name: "Outreach audit trail" })).toBeVisible();
  });

  test("TC007 creates a sealed batch from an exact selected contact", async ({ page }) => {
    await page.goto(`/campaigns/${ids.batchCampaign}`);
    await page.getByLabel("Batch Alice <batch.alice@example.com>").check();
    await page.getByPlaceholder("Optional selection note").fill("TC007 exact selection");
    await page.getByRole("button", { name: "Seal exact selection" }).click();

    await expect(page).toHaveURL(/ok=batch_sealed/);
    await expect(page.getByRole("option", { name: /Batch 1 · 1 selected/ })).toBeAttached();
  });

  test("TC008 approves a pending draft from draft detail", async ({ page }) => {
    await page.goto(`/drafts/${ids.approveDraft}`);
    await page.getByLabel("Decision Note (Optional)").fill("TC008 approved");
    await page.getByRole("button", { name: "Approve Draft" }).click();
    await expect(page).toHaveURL(/\/drafts\?ok=decision_recorded/);
    await page.goto(`/drafts/${ids.approveDraft}`);

    await expect(page.getByText(/Decision recorded: APPROVED/)).toBeVisible();
    await expect(page.getByText("TC008 approved")).toBeVisible();
  });

  test("TC012 rejects a different pending draft with a reason", async ({ page }) => {
    await page.goto(`/drafts/${ids.rejectDraft}`);
    await page.getByLabel("Decision Note (Optional)").fill("TC012 rejected after review");
    await page.getByRole("button", { name: "Reject", exact: true }).click();
    await expect(page).toHaveURL(/\/drafts\?ok=decision_recorded/);
    await page.goto(`/drafts/${ids.rejectDraft}`);

    await expect(page.getByText(/Decision recorded: REJECTED/)).toBeVisible();
    await expect(page.getByText("TC012 rejected after review")).toBeVisible();
  });

  test("TC013 reaches an immutable outreach record from campaign detail", async ({ page }) => {
    await page.goto(`/campaigns/${ids.auditCampaign}`);
    await page.getByRole("link", { name: "chain" }).click();

    await expect(page.getByText("draft.approved")).toBeVisible();
    await expect(page.getByText("send.provider_accepted")).toBeVisible();
  });

  test("TC015 registers a document through stable labels", async ({ page }) => {
    await page.goto("/sync");
    await page.getByLabel("Spreadsheet file ID").fill("testsprite-registered-sheet");
    await page.getByLabel("Title (optional)").fill("TC015 Registered Sheet");
    await page.getByLabel("Header map").fill("email=A,name=B");
    await page.getByRole("button", { name: "Register document" }).click();

    await expect(page).toHaveURL(/ok=registered/);
    await expect(page.getByText("TC015 Registered Sheet")).toBeVisible();
  });

  test("TC016 renders valid outreach state and history", async ({ page }) => {
    await page.goto(`/outreach/${ids.auditOutreach}`);

    await expect(page.getByText("PROVIDER_ACCEPTED", { exact: true }).first()).toBeVisible();
    await expect(page.getByRole("heading", { name: /Audit chain \(2 events\)/ })).toBeVisible();
  });

  test("TC016 invalid dynamic IDs render Not Found without a React crash", async ({ page }) => {
    await page.goto("/outreach/1");

    await expect(page.getByRole("heading", { name: "Not found" })).toBeVisible();
    await expect(page.getByText("Something failed")).not.toBeVisible();
  });

  test("TC023 displays approval evidence in the audit chain", async ({ page }) => {
    await page.goto(`/outreach/${ids.auditOutreach}`);

    await expect(page.getByText("draft.approved")).toBeVisible();
    await expect(page.getByText("user:e2e-reviewer")).toBeVisible();
    await expect(page.getByText(/content_hash/)).toBeVisible();
  });

  test("TC028 displays provider delivery events", async ({ page }) => {
    await page.goto(`/outreach/${ids.auditOutreach}`);

    await expect(
      page.getByRole("heading", { name: "Provider delivery events (1)" }),
    ).toBeVisible();
    await expect(page.getByText("provider_accepted", { exact: true })).toBeVisible();
    await expect(page.getByText("testsprite-provider-event")).toBeVisible();
  });

  test("TC017 resolves a deterministic paused thread", async ({ page }) => {
    await page.goto("/controls");
    await expect(page.getByText("ambiguous")).toBeVisible();
    await page.getByRole("button", { name: "Confirm Reply" }).click();

    await expect(page).toHaveURL(/ok=resolved/);
    await expect(page.getByText("No threads awaiting human review")).toBeVisible();
  });

  test("TC018 replays a deterministic dead-letter item", async ({ page }) => {
    await page.goto("/controls");
    await expect(page.getByText("testsprite_policy_block")).toBeVisible();
    await page.getByRole("button", { name: "Replay Job →" }).click();

    await expect(page).toHaveURL(/ok=replayed/);
    await expect(page.getByText("Dead-letter queue is clear")).toBeVisible();
  });

  test("TC022 resolves a deterministic synchronization conflict", async ({ page }) => {
    await page.goto("/sync");
    await expect(page.getByText("audit.updated@example.com")).toBeVisible();
    await page.getByRole("button", { name: "platform wins" }).click();

    await expect(page).toHaveURL(/ok=resolved/);
    await expect(page.getByText("No quarantined conflicts")).toBeVisible();
  });

  test("TC026 saves an unverified sender without making it selectable", async ({ page }) => {
    const email = "testsprite-unverified@example.com";
    await page.goto("/settings");
    await page.getByLabel("Email address").last().fill(email);
    await page.getByLabel("Display name").last().fill("TestSprite Unverified");
    await page.getByLabel("Physical postal address").last().fill("26 Test Street, Test City");
    await page.getByRole("button", { name: "Add sending identity" }).click();

    await expect(page).toHaveURL(/ok=sending_identity_added/);
    await expect(page.getByText(email)).toBeVisible();
    await expect(page.getByText("Reconnect Gmail")).toBeVisible();

    await page.goto("/campaigns");
    await expect(page.getByLabel("Sending Identity")).not.toContainText(email);
  });

  test("TC027 opens the claim queue rather than the draft queue", async ({ page }) => {
    await page.goto("/claims");

    await expect(
      page.getByRole("heading", { name: "Verified Claims & Profile Links" }),
    ).toBeVisible();
    await expect(page.getByText("Led an unverified migration project.")).toBeVisible();
    await expect(page.getByText("Unverified").first()).toBeVisible();
  });

  test("TC029 reconciles a deterministic recovery run", async ({ page }) => {
    await page.goto("/ops");
    await expect(page.getByText("testsprite-e2e-backup.sql.gz.enc").first()).toBeVisible();
    await page.getByRole("button", { name: "Run reconciliation" }).click();

    await expect(page).toHaveURL(/ok=reconciled/);
    await expect(page.getByText("reconciled").first()).toBeVisible();
  });

  test("TC030 confirms the reconciled recovery run", async ({ page }) => {
    const opsResponse = await page.request.get("http://127.0.0.1:8010/api/v1/ops", {
      headers: { "x-automail-token": "automail-e2e-token" },
    });
    expect(opsResponse.ok()).toBeTruthy();
    const ops = (await opsResponse.json()) as { recovery: { id: string } | null; missing: string[] };
    if (ops.recovery && ops.missing.length > 0) {
      const reconcileResponse = await page.request.post(
        `http://127.0.0.1:8010/api/v1/ops/recovery/${ops.recovery.id}/reconcile`,
        { headers: { "x-automail-token": "automail-e2e-token" }, data: {} },
      );
      expect(reconcileResponse.ok()).toBeTruthy();
    }
    await page.goto("/ops");
    const confirmField = page.getByPlaceholder("type CONFIRM");
    await expect(confirmField).toBeVisible();
    await confirmField.fill("CONFIRM");
    await page.getByPlaceholder("notes (optional)").fill("TC030 operator confirmation");
    await page.getByRole("button", { name: "Confirm", exact: true }).click();

    await expect(page).toHaveURL(/ok=confirmed/);
    await expect(page.getByText("confirmed").first()).toBeVisible();
  });
});

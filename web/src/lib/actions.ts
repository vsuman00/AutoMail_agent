"use server";

/**
 * Server Actions — the Next.js counterparts of the HTML form POSTs in the
 * Jinja UI. Every action forwards to the `/api/v1` JSON API, revalidates the
 * affected pages, and redirects back with `?ok=` / `?error=` so pages work as
 * plain forms (no client JS required), exactly like the HTMX UI's POST→303.
 */

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";

import { ApiError, apiPatch, apiPost, apiUpload } from "@/lib/api";
import type { ImportSummary } from "@/lib/types";

function withQuery(path: string, params: Record<string, string>): string {
  const qs = new URLSearchParams(params);
  return `${path}?${qs.toString()}`;
}

/** Run a mutation and convert ApiError into a message (null = success). */
async function attempt(fn: () => Promise<unknown>): Promise<string | null> {
  try {
    await fn();
    return null;
  } catch (err) {
    if (err instanceof ApiError) return err.message;
    throw err;
  }
}

function field(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value.trim() : "";
}

// ---------------------------------------------------------------- campaigns

export async function createCampaignAction(formData: FormData): Promise<void> {
  const name = field(formData, "name");
  const contact_ids = formData
    .getAll("contact_ids")
    .filter((value): value is string => typeof value === "string" && value.length > 0);
  let id = "";
  const err = await attempt(async () => {
    const res = await apiPost<{ id: string }>("/api/v1/campaigns", {
      name,
      template_version_id: field(formData, "template_version_id"),
      sending_identity_id: field(formData, "sending_identity_id"),
      contact_ids,
    });
    id = res.id;
  });
  revalidatePath("/campaigns");
  if (err || !id) redirect(withQuery("/campaigns", { error: err ?? "create_failed" }));
  redirect(`/campaigns/${id}`);
}

export async function campaignAction(
  campaignId: string,
  formData: FormData,
): Promise<void> {
  const action = field(formData, "action");
  let operationId = "";
  const err = await attempt(async () => {
    const response = await apiPost<{ operation?: { id: string } }>(
      `/api/v1/campaigns/${campaignId}/action`,
      { action, batch_id: field(formData, "batch_id") || null },
    );
    operationId = response.operation?.id ?? "";
  });
  revalidatePath(`/campaigns/${campaignId}`);
  revalidatePath("/campaigns");
  revalidatePath("/drafts");
  redirect(
    err
      ? withQuery(`/campaigns/${campaignId}`, { error: err })
      : withQuery(
          `/campaigns/${campaignId}`,
          { ok: operationId ? `operation:${operationId}` : `action:${action}` },
        ),
  );
}

export async function createCampaignBatchAction(
  campaignId: string,
  formData: FormData,
): Promise<void> {
  const contact_ids = formData
    .getAll("contact_ids")
    .filter((value): value is string => typeof value === "string" && value.length > 0);
  const err = await attempt(() =>
    apiPost(`/api/v1/campaigns/${campaignId}/batches`, {
      contact_ids,
      attachment_mode: "none",
      selection_note: field(formData, "selection_note"),
    }),
  );
  revalidatePath(`/campaigns/${campaignId}`);
  redirect(
    err
      ? withQuery(`/campaigns/${campaignId}`, { error: err })
      : withQuery(`/campaigns/${campaignId}`, { ok: "batch_sealed" }),
  );
}

export async function cancelOperationAction(
  campaignId: string,
  operationId: string,
): Promise<void> {
  const err = await attempt(() => apiPost(`/api/v1/operations/${operationId}/cancel`));
  revalidatePath(`/campaigns/${campaignId}`);
  redirect(
    err
      ? withQuery(`/campaigns/${campaignId}`, { error: err })
      : withQuery(`/campaigns/${campaignId}`, { ok: "operation_cancelled" }),
  );
}

export async function retryOperationAction(
  campaignId: string,
  operationId: string,
): Promise<void> {
  const err = await attempt(() => apiPost(`/api/v1/operations/${operationId}/retry`));
  revalidatePath(`/campaigns/${campaignId}`);
  redirect(
    err
      ? withQuery(`/campaigns/${campaignId}`, { error: err })
      : withQuery(`/campaigns/${campaignId}`, { ok: "operation_retried" }),
  );
}

// ------------------------------------------------------------------ drafts

export async function draftDecisionAction(
  draftId: string,
  formData: FormData,
): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/drafts/${draftId}/decision`, {
      decision: field(formData, "decision"),
      note: field(formData, "note"),
    }),
  );
  revalidatePath("/drafts");
  redirect(err ? withQuery(`/drafts/${draftId}`, { error: err }) : withQuery("/drafts", { ok: "decision_recorded" }));
}

// ------------------------------------------------------------------ claims

export async function importClaimsAction(formData: FormData): Promise<void> {
  let imported = 0;
  const err = await attempt(async () => {
    const res = await apiPost<{ imported: number }>("/api/v1/claims/import", {
      resume_block: field(formData, "resume_block"),
    });
    imported = res.imported;
  });
  revalidatePath("/claims");
  redirect(
    err ? withQuery("/claims", { error: err }) : withQuery("/claims", { ok: `imported:${imported}` }),
  );
}

export async function claimAction(claimId: string, formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/claims/${claimId}/action`, { action: field(formData, "action") }),
  );
  revalidatePath("/claims");
  redirect(err ? withQuery("/claims", { error: err }) : withQuery("/claims", { ok: "done" }));
}

export async function updateLinksAction(formData: FormData): Promise<void> {
  const rawLinks = field(formData, "links");
  const links = rawLinks
    .split(/[\n,]+/)
    .map((l) => l.trim())
    .filter(Boolean);
  const err = await attempt(() => apiPost("/api/v1/claims/links", { links }));
  revalidatePath("/claims");
  redirect(err ? withQuery("/claims", { error: err }) : withQuery("/claims", { ok: "links_updated" }));
}

// -------------------------------------------------------------------- sync

export async function registerDocumentAction(formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost("/api/v1/sync/documents", {
      external_id: field(formData, "external_id"),
      title: field(formData, "title"),
      sheet_tab: field(formData, "sheet_tab") || "Sheet1",
      header_map: field(formData, "header_map"),
    }),
  );
  revalidatePath("/sync");
  redirect(err ? withQuery("/sync", { error: err }) : withQuery("/sync", { ok: "registered" }));
}

export async function runSyncAction(documentId: string): Promise<void> {
  const err = await attempt(() => apiPost(`/api/v1/sync/documents/${documentId}/run`));
  revalidatePath("/sync");
  redirect(err ? withQuery("/sync", { error: err }) : withQuery("/sync", { ok: "sync_queued" }));
}

export async function resolveConflictAction(
  conflictId: string,
  formData: FormData,
): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/sync/conflicts/${conflictId}/resolve`, {
      resolution: field(formData, "resolution"),
    }),
  );
  revalidatePath("/sync");
  redirect(err ? withQuery("/sync", { error: err }) : withQuery("/sync", { ok: "resolved" }));
}

// --------------------------------------------------------------- settings

function sendingIdentityBody(formData: FormData) {
  return {
    email: field(formData, "email"),
    display_name: field(formData, "display_name"),
    physical_postal_address: field(formData, "physical_postal_address"),
  };
}

export async function createSendingIdentityAction(formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost("/api/v1/settings/sending-identities", sendingIdentityBody(formData)),
  );
  revalidatePath("/settings");
  revalidatePath("/campaigns");
  redirect(
    err
      ? withQuery("/settings", { error: err })
      : withQuery("/settings", { ok: "sending_identity_added" }),
  );
}

export async function updateSendingIdentityAction(
  identityId: string,
  formData: FormData,
): Promise<void> {
  const err = await attempt(() =>
    apiPatch(
      `/api/v1/settings/sending-identities/${identityId}`,
      sendingIdentityBody(formData),
    ),
  );
  revalidatePath("/settings");
  revalidatePath("/campaigns");
  redirect(
    err
      ? withQuery("/settings", { error: err })
      : withQuery("/settings", { ok: "sending_identity_updated" }),
  );
}

/** Live Gmail check — no worker, no CLI. Calls the API directly. */
export async function verifyGmailAction(): Promise<void> {
  const err = await attempt(() => apiPost("/api/v1/settings/gmail/verify"));
  revalidatePath("/settings");
  redirect(
    err ? withQuery("/settings", { error: err }) : withQuery("/settings", { ok: "gmail_verified" }),
  );
}

/** Live sheet check for a given link/id — no worker needed. */
export async function verifySheetAction(formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost("/api/v1/settings/sheets/verify", {
      link: field(formData, "link"),
      sheet_tab: field(formData, "sheet_tab") || "Sheet1",
    }),
  );
  revalidatePath("/settings");
  redirect(
    err ? withQuery("/settings", { error: err }) : withQuery("/settings", { ok: "sheets_verified" }),
  );
}

/** Attach (and verify) the contacts sheet link; registers it for sync. */
export async function setSheetAction(formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost("/api/v1/settings/sheet", {
      link: field(formData, "link"),
      sheet_tab: field(formData, "sheet_tab") || "Sheet1",
      title: field(formData, "title"),
      header_map: field(formData, "header_map"),
      verify_link: true,
    }),
  );
  revalidatePath("/settings");
  revalidatePath("/sync");
  redirect(
    err ? withQuery("/settings", { error: err }) : withQuery("/settings", { ok: "sheet_registered" }),
  );
}

// --------------------------------------------------------------- controls

export async function haltAction(formData: FormData): Promise<void> {
  const scopeId = field(formData, "scope_id");
  const err = await attempt(() =>
    apiPost("/api/v1/controls/halt", {
      scope: field(formData, "scope") || "global",
      scope_id: scopeId || null,
      reason: field(formData, "reason") || "manual halt",
    }),
  );
  revalidatePath("/controls");
  redirect(err ? withQuery("/controls", { error: err }) : withQuery("/controls", { ok: "halt_set" }));
}

export async function resumeAction(formData: FormData): Promise<void> {
  const scopeId = field(formData, "scope_id");
  const err = await attempt(() =>
    apiPost("/api/v1/controls/resume", {
      scope: field(formData, "scope") || "global",
      scope_id: scopeId || null,
      confirm: field(formData, "confirm"),
    }),
  );
  revalidatePath("/controls");
  revalidatePath("/ops");
  redirect(
    err ? withQuery("/controls", { error: err }) : withQuery("/controls", { ok: "resumed" }),
  );
}

export async function resolvePausedAction(
  threadId: string,
  formData: FormData,
): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/controls/paused/${threadId}/resolve`, {
      action: field(formData, "action"),
    }),
  );
  revalidatePath("/controls");
  redirect(err ? withQuery("/controls", { error: err }) : withQuery("/controls", { ok: "resolved" }));
}

export async function replayDlqAction(itemId: string): Promise<void> {
  const err = await attempt(() => apiPost(`/api/v1/controls/dlq/${itemId}/replay`));
  revalidatePath("/controls");
  redirect(err ? withQuery("/controls", { error: err }) : withQuery("/controls", { ok: "replayed" }));
}

// ------------------------------------------------------------------ import

export type ImportResult =
  | { ok: true; summary: ImportSummary }
  | { ok: false; error: string };

export async function uploadImportAction(formData: FormData): Promise<ImportResult> {
  const file = formData.get("file");
  if (!(file instanceof File) || file.size === 0) {
    return { ok: false, error: "Choose a CSV or XLSX file first." };
  }
  try {
    const summary = await apiUpload<ImportSummary>("/api/v1/import", file);
    revalidatePath("/");
    revalidatePath("/campaigns");
    return { ok: true, summary };
  } catch (err) {
    return { ok: false, error: err instanceof ApiError ? err.message : "Upload failed." };
  }
}

function parsePasteGrid(raw: string): Record<string, string>[] {
  const lines = raw.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  if (lines.length < 2) return [];
  const delimiter = lines[0].includes("\t") ? "\t" : ",";
  const headers = lines[0].split(delimiter).map((value) => value.trim());
  return lines.slice(1).map((line) => {
    const values = line.split(delimiter);
    return Object.fromEntries(headers.map((header, index) => [header, values[index]?.trim() ?? ""]));
  });
}

export async function intakeContactsAction(formData: FormData): Promise<ImportResult> {
  const source = field(formData, "mode") === "paste" ? "paste" : "manual";
  const rows = source === "manual"
    ? [{
        email: field(formData, "email"),
        name: field(formData, "name"),
        company: field(formData, "company"),
        title: field(formData, "title"),
        region: field(formData, "region"),
      }]
    : parsePasteGrid(field(formData, "grid"));
  if (rows.length === 0) return { ok: false, error: "Add one manual row or a header plus pasted rows." };
  try {
    const summary = await apiPost<ImportSummary>("/api/v1/contacts/intake", { source, rows });
    revalidatePath("/");
    revalidatePath("/campaigns");
    return { ok: true, summary };
  } catch (err) {
    return { ok: false, error: err instanceof ApiError ? err.message : "Intake failed." };
  }
}

// --------------------------------------------------------------------- ops

export async function runRetentionAction(): Promise<void> {
  const err = await attempt(() => apiPost("/api/v1/ops/retention/run"));
  revalidatePath("/ops");
  redirect(err ? withQuery("/ops", { error: err }) : withQuery("/ops", { ok: "retention_queued" }));
}

export async function recoveryReconcileAction(runId: string): Promise<void> {
  const err = await attempt(() => apiPost(`/api/v1/ops/recovery/${runId}/reconcile`));
  revalidatePath("/ops");
  redirect(err ? withQuery("/ops", { error: err }) : withQuery("/ops", { ok: "reconciled" }));
}

export async function recoveryConfirmAction(runId: string, formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/ops/recovery/${runId}/confirm`, {
      confirm: field(formData, "confirm"),
      notes: field(formData, "notes"),
    }),
  );
  revalidatePath("/ops");
  redirect(err ? withQuery("/ops", { error: err }) : withQuery("/ops", { ok: "confirmed" }));
}

export async function recoveryResumeAction(runId: string, formData: FormData): Promise<void> {
  const err = await attempt(() =>
    apiPost(`/api/v1/ops/recovery/${runId}/resume`, { confirm: field(formData, "confirm") }),
  );
  revalidatePath("/ops");
  revalidatePath("/controls");
  redirect(err ? withQuery("/ops", { error: err }) : withQuery("/ops", { ok: "resumed" }));
}

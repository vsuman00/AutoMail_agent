"use client";

import { useActionState } from "react";

import { SubmitButton } from "@/components/forms";
import { inputCls } from "@/components/ui";
import { intakeContactsAction, uploadImportAction, type ImportResult } from "@/lib/actions";
import type { ImportSummary } from "@/lib/types";

/** CSV/XLSX upload form — shows the import summary (incl. quarantined rows)
 * returned by the server action, no redirect needed. */
export function ImportForm() {
  const [state, formAction] = useActionState<ImportResult | null, FormData>(
    (_prev, formData) => uploadImportAction(formData),
    null,
  );

  return (
    <div className="space-y-4">
      <form action={formAction} className="flex flex-wrap items-end gap-3">
        <div className="min-w-72 flex-1">
          <label htmlFor="file" className="mb-1 block text-xs font-medium uppercase tracking-wide text-zinc-500">
            Contact sheet (.csv / .xlsx)
          </label>
          <input
            id="file"
            name="file"
            type="file"
            accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            required
            className={`${inputCls} file:mr-3 file:rounded-md file:border-0 file:bg-zinc-800 file:px-3 file:py-1.5 file:text-sm file:text-zinc-200`}
          />
        </div>
        <SubmitButton>Upload &amp; validate</SubmitButton>
      </form>

      {state?.ok === false ? (
        <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-300">
          {state.error}
        </div>
      ) : null}

      {state?.ok === true ? (
        <ImportSummaryView summary={state.summary} />
      ) : null}
    </div>
  );
}

export function ManualImportForm() {
  const [state, formAction] = useActionState<ImportResult | null, FormData>(
    (_prev, formData) => intakeContactsAction(formData),
    null,
  );
  return (
    <div className="space-y-4">
      <form action={formAction} className="grid gap-3 sm:grid-cols-2">
        <input type="hidden" name="mode" value="manual" />
        {(["email", "name", "company", "title", "region"] as const).map((name) => (
          <div key={name} className={name === "email" ? "sm:col-span-2" : ""}>
            <label htmlFor={`manual-${name}`} className="mb-1 block text-xs font-medium uppercase tracking-wide text-zinc-500">
              {name}
            </label>
            <input id={`manual-${name}`} name={name} required={name === "email"} className={inputCls} />
          </div>
        ))}
        <SubmitButton>Validate manual contact</SubmitButton>
      </form>
      <form action={formAction} className="space-y-2">
        <input type="hidden" name="mode" value="paste" />
        <label htmlFor="paste-grid" className="block text-xs font-medium uppercase tracking-wide text-zinc-500">
          Paste grid (header row, then tab- or comma-separated rows)
        </label>
        <textarea id="paste-grid" name="grid" rows={6} className={inputCls} placeholder="email\tname\tcompany\nrecruiter@example.com\tJane Doe\tAcme" />
        <SubmitButton>Validate pasted rows</SubmitButton>
      </form>
      {state?.ok === false ? <p className="text-sm text-red-300">{state.error}</p> : null}
      {state?.ok === true ? <ImportSummaryView summary={state.summary} /> : null}
    </div>
  );
}

function ImportSummaryView({ summary }: { summary: ImportSummary }) {
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <SummaryStat label="Rows" value={summary.total} />
        <SummaryStat label="Imported" value={summary.imported} tone="text-emerald-300" />
        <SummaryStat label="Duplicates" value={summary.duplicates} tone="text-amber-300" />
        <SummaryStat label="Quarantined" value={summary.quarantined.length} tone={summary.quarantined.length ? "text-red-300" : "text-zinc-50"} />
      </div>
      <p className="text-xs text-zinc-500">Batch {summary.batch_id}</p>
      {summary.quarantined.length > 0 ? (
        <ul className="space-y-1 text-xs text-red-300">
          {summary.quarantined.map((row, index) => (
            <li key={index}>
              Row {String(row.row_no ?? index + 2)}: {String(row.error ?? "quarantined")} ({String(row.email ?? "no email")})
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function SummaryStat({ label, value, tone = "text-zinc-50" }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
      <div className={`text-2xl font-semibold tabular-nums ${tone}`}>{value}</div>
      <div className="mt-1 text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</div>
    </div>
  );
}

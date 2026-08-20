"use client";

import { useActionState } from "react";

import { SubmitButton } from "@/components/forms";
import { inputCls } from "@/components/ui";
import { uploadImportAction, type ImportResult } from "@/lib/actions";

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
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <SummaryStat label="Rows" value={state.summary.total} />
            <SummaryStat label="Imported" value={state.summary.imported} tone="text-emerald-300" />
            <SummaryStat label="Duplicates" value={state.summary.duplicates} tone="text-amber-300" />
            <SummaryStat
              label="Quarantined"
              value={state.summary.quarantined.length}
              tone={state.summary.quarantined.length ? "text-red-300" : "text-zinc-50"}
            />
          </div>
          <p className="text-xs text-zinc-500">Batch {state.summary.batch_id}</p>
          {state.summary.quarantined.length > 0 ? (
            <div className="overflow-hidden rounded-lg border border-zinc-800">
              <table className="w-full border-collapse">
                <thead className="bg-zinc-900">
                  <tr>
                    <th className="px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-zinc-500">Row</th>
                    <th className="px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-zinc-500">Reason</th>
                    <th className="px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-zinc-500">Email (as written)</th>
                  </tr>
                </thead>
                <tbody>
                  {state.summary.quarantined.map((row, i) => (
                    <tr key={i} className="border-t border-zinc-800/80">
                      <td className="px-3 py-2 text-sm tabular-nums text-zinc-400">{String(row.row_no ?? row.row ?? i + 2)}</td>
                      <td className="px-3 py-2 text-sm text-red-300">{String(row.error ?? "quarantined")}</td>
                      <td className="px-3 py-2 text-sm text-zinc-400">{String(row.email ?? "—")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </div>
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

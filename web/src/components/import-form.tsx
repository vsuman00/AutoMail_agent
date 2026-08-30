"use client";

import { useActionState } from "react";

import { SubmitButton } from "@/components/forms";
import { Badge, inputCls } from "@/components/ui";
import { intakeContactsAction, uploadImportAction, type ImportResult } from "@/lib/actions";
import type { ImportSummary } from "@/lib/types";

/** CSV/XLSX upload form — displays instant validation feedback without page reloads. */
export function ImportForm() {
  const [state, formAction] = useActionState<ImportResult | null, FormData>(
    (_prev, formData) => uploadImportAction(formData),
    null,
  );

  return (
    <div className="space-y-6">
      <form action={formAction} className="space-y-4">
        <div>
          <label htmlFor="file" className="mb-2 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Select Spreadsheet (.csv or .xlsx)
          </label>
          <input
            id="file"
            name="file"
            type="file"
            accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            required
            className={`${inputCls} py-2.5 file:mr-4 file:rounded-md file:border-0 file:bg-[#222222] file:px-3 file:py-1 file:text-xs file:font-semibold file:text-white hover:file:bg-[#333333] cursor-pointer`}
          />
        </div>
        <SubmitButton variant="primary" className="w-full sm:w-auto">
          Upload & Validate Sheet
        </SubmitButton>
      </form>

      {state?.ok === false ? (
        <div className="rounded-lg border border-red-800/50 bg-red-950/30 p-4 text-xs font-medium text-red-200">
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
    <div className="space-y-6">
      <form action={formAction} className="space-y-4">
        <input type="hidden" name="mode" value="manual" />
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="manual-email" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Email Address *
            </label>
            <input
              id="manual-email"
              name="email"
              type="email"
              required
              placeholder="recruiter@company.com"
              className={inputCls}
            />
          </div>
          <div>
            <label htmlFor="manual-name" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Full Name
            </label>
            <input
              id="manual-name"
              name="name"
              placeholder="e.g. Jane Doe"
              className={inputCls}
            />
          </div>
          <div>
            <label htmlFor="manual-company" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Company
            </label>
            <input
              id="manual-company"
              name="company"
              placeholder="e.g. Acme Corp"
              className={inputCls}
            />
          </div>
          <div>
            <label htmlFor="manual-title" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Role / Title
            </label>
            <input
              id="manual-title"
              name="title"
              placeholder="e.g. Tech Lead Recruiter"
              className={inputCls}
            />
          </div>
          <div>
            <label htmlFor="manual-region" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-zinc-400">
              Country / Region Code
            </label>
            <input
              id="manual-region"
              name="region"
              placeholder="e.g. US or EU"
              className={inputCls}
            />
          </div>
        </div>
        <SubmitButton variant="secondary" className="w-full">
          Add Single Contact
        </SubmitButton>
      </form>

      {/* Paste Grid alternative */}
      <div className="border-t border-[#262626] pt-5">
        <form action={formAction} className="space-y-3">
          <input type="hidden" name="mode" value="paste" />
          <label htmlFor="paste-grid" className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
            Paste Tabular Rows (Header + Data)
          </label>
          <textarea
            id="paste-grid"
            name="grid"
            rows={4}
            className={`${inputCls} font-mono text-xs`}
            placeholder={"email\tname\tcompany\nrecruiter@example.com\tJane Doe\tAcme"}
          />
          <SubmitButton variant="secondary" className="w-full">
            Parse & Validate Pasted Rows
          </SubmitButton>
        </form>
      </div>

      {state?.ok === false ? (
        <div className="rounded-lg border border-red-800/50 bg-red-950/30 p-3 text-xs text-red-200">
          {state.error}
        </div>
      ) : null}

      {state?.ok === true ? (
        <ImportSummaryView summary={state.summary} />
      ) : null}
    </div>
  );
}

function ImportSummaryView({ summary }: { summary: ImportSummary }) {
  return (
    <div className="rounded-xl border border-[#2a2a2a] bg-[#111111] p-5 space-y-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
          Validation Summary
        </span>
        <Badge tone="zinc">Batch #{summary.batch_id.slice(0, 8)}</Badge>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#222222] bg-[#0c0c0c] p-3">
          <div className="text-xl font-bold text-white font-mono">{summary.total}</div>
          <div className="text-[11px] text-zinc-500 font-medium mt-0.5">Total Rows</div>
        </div>
        <div className="rounded-lg border border-[#222222] bg-[#0c0c0c] p-3">
          <div className="text-xl font-bold text-emerald-400 font-mono">{summary.imported}</div>
          <div className="text-[11px] text-zinc-500 font-medium mt-0.5">Imported</div>
        </div>
        <div className="rounded-lg border border-[#222222] bg-[#0c0c0c] p-3">
          <div className="text-xl font-bold text-amber-400 font-mono">{summary.duplicates}</div>
          <div className="text-[11px] text-zinc-500 font-medium mt-0.5">Duplicates</div>
        </div>
        <div className="rounded-lg border border-[#222222] bg-[#0c0c0c] p-3">
          <div className={`text-xl font-bold font-mono ${summary.quarantined.length ? "text-red-400" : "text-zinc-400"}`}>
            {summary.quarantined.length}
          </div>
          <div className="text-[11px] text-zinc-500 font-medium mt-0.5">Quarantined</div>
        </div>
      </div>

      {summary.quarantined.length > 0 ? (
        <div className="space-y-1.5 rounded-lg border border-red-900/40 bg-red-950/20 p-3">
          <div className="text-xs font-semibold text-red-300">Quarantine Reason Details:</div>
          <ul className="space-y-1 font-mono text-[11px] text-red-300/90">
            {summary.quarantined.map((row, index) => (
              <li key={index}>
                • Row {String(row.row_no ?? index + 2)}: {String(row.error ?? "quarantined")} ({String(row.email ?? "no email")})
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

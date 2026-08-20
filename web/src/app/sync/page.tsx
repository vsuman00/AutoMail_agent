import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  EmptyState,
  Flash,
  inputCls,
  labelCls,
  PageHeader,
  StateBadge,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import { registerDocumentAction, resolveConflictAction, runSyncAction } from "@/lib/actions";
import { apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { SyncState } from "@/lib/types";

export default async function SyncPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const data = await apiGet<SyncState>("/api/v1/sync");

  return (
    <>
      <PageHeader
        title="Sheet sync"
        description="The database is authoritative; the sheet is an import source and an export target for platform-owned columns only. Conflicts quarantine until you resolve them."
      />
      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <div className="space-y-6">
          <Card title={`Tracked documents (${data.documents.length})`}>
            {data.documents.length === 0 ? (
              <EmptyState title="No sheets registered" hint="Register one with the form." />
            ) : (
              <div className="overflow-x-auto">
                <table className={tableCls}>
                  <thead>
                    <tr>
                      <th className={thCls}>Document</th>
                      <th className={thCls}>State</th>
                      <th className={thCls}>Rows</th>
                      <th className={thCls}>Pending</th>
                      <th className={thCls}>Failed</th>
                      <th className={thCls}>Conflicts</th>
                      <th className={thCls}>Last sync</th>
                      <th className={thCls} />
                    </tr>
                  </thead>
                  <tbody>
                    {data.documents.map(({ document: d, mappings, pending, failed, conflicts }) => (
                      <tr key={d.id} className={trCls}>
                        <td className={tdCls}>
                          <div className="font-medium text-zinc-200">{d.title}</div>
                          <div className="text-xs text-zinc-500">
                            {d.sheet_tab} · {d.external_id}
                          </div>
                        </td>
                        <td className={tdCls}>
                          <StateBadge state={d.sync_state} />
                        </td>
                        <td className={`${tdCls} tabular-nums`}>{mappings}</td>
                        <td className={`${tdCls} tabular-nums`}>{pending}</td>
                        <td className={`${tdCls} tabular-nums ${failed ? "text-red-300" : ""}`}>
                          {failed}
                        </td>
                        <td className={`${tdCls} tabular-nums ${conflicts ? "text-amber-300" : ""}`}>
                          {conflicts}
                        </td>
                        <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(d.last_sync_at)}</td>
                        <td className={tdCls}>
                          <form action={runSyncAction.bind(null, d.id)}>
                            <SubmitButton variant="ghost" className="px-2 py-1 text-xs">
                              Run sync
                            </SubmitButton>
                          </form>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title={`Open conflicts (${data.conflicts.length})`}>
            {data.conflicts.length === 0 ? (
              <EmptyState title="No quarantined conflicts" />
            ) : (
              <ul className="space-y-4">
                {data.conflicts.map((conflict) => (
                  <li key={conflict.id} className="rounded-lg border border-zinc-800 p-4">
                    <div className="mb-2 flex items-center gap-2">
                      <Badge tone="amber">{conflict.field}</Badge>
                      <span className="text-xs text-zinc-500">
                        row {conflict.external_row_id ?? "?"} · detected{" "}
                        {fmtDateTime(conflict.detected_at)}
                      </span>
                    </div>
                    <div className="grid gap-2 text-sm sm:grid-cols-2">
                      <div className="rounded-md bg-zinc-950 p-2">
                        <div className="text-xs uppercase tracking-wide text-zinc-500">Sheet</div>
                        <div className="text-zinc-300">{conflict.sheet_value || "∅"}</div>
                      </div>
                      <div className="rounded-md bg-zinc-950 p-2">
                        <div className="text-xs uppercase tracking-wide text-zinc-500">Platform</div>
                        <div className="text-zinc-300">{conflict.platform_value || "∅"}</div>
                      </div>
                    </div>
                    <form
                      action={resolveConflictAction.bind(null, conflict.id)}
                      className="mt-3 flex flex-wrap gap-1.5"
                    >
                      {data.resolutions.map((resolution) => (
                        <SubmitButton
                          key={resolution}
                          name="resolution"
                          value={resolution}
                          variant="ghost"
                          className="px-2 py-1 text-xs"
                        >
                          {resolution.replace(/_/g, " ")}
                        </SubmitButton>
                      ))}
                    </form>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <Card title="Register a sheet">
          <form action={registerDocumentAction} className="space-y-3">
            <div>
              <label htmlFor="external_id" className={labelCls}>
                Spreadsheet file ID
              </label>
              <input
                id="external_id"
                name="external_id"
                required
                placeholder="1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"
                className={`${inputCls} font-mono text-xs`}
              />
            </div>
            <div>
              <label htmlFor="title" className={labelCls}>
                Title (optional)
              </label>
              <input id="title" name="title" placeholder="Recruiter tracker" className={inputCls} />
            </div>
            <div>
              <label htmlFor="sheet_tab" className={labelCls}>
                Tab
              </label>
              <input id="sheet_tab" name="sheet_tab" defaultValue="Sheet1" className={inputCls} />
            </div>
            <div>
              <label htmlFor="header_map" className={labelCls}>
                Header map
              </label>
              <input
                id="header_map"
                name="header_map"
                placeholder="email=A,name=B,company=C,title=D,region=E"
                className={`${inputCls} font-mono text-xs`}
              />
              <p className="mt-1 text-xs text-zinc-500">
                field=column-letter pairs. Unmapped fields fall back to the default direction
                matrix.
              </p>
            </div>
            <SubmitButton className="w-full">Register document</SubmitButton>
          </form>
        </Card>
      </div>
    </>
  );
}


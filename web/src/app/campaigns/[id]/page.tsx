import Link from "next/link";
import { notFound } from "next/navigation";

import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  EmptyState,
  Flash,
  PageHeader,
  StateBadge,
  inputCls,
  labelCls,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import {
  cancelOperationAction,
  campaignAction,
  createCampaignBatchAction,
  retryOperationAction,
} from "@/lib/actions";
import { ApiError, apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { CampaignDetailPayload } from "@/lib/types";

const LIFECYCLE: Array<{ action: string; label: string; hint: string }> = [
  { action: "validate", label: "Validate eligibility", hint: "policy check per member" },
  { action: "approve", label: "Approve", hint: "locks the policy snapshot" },
];

export default async function CampaignDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const { id } = await params;
  const query = await searchParams;
  let data: CampaignDetailPayload;
  try {
    data = await apiGet<CampaignDetailPayload>(`/api/v1/campaigns/${id}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  const { campaign: c, members, outreaches, batches, operations } = data;
  const boundAction = campaignAction.bind(null, id);
  const boundCreateBatch = createCampaignBatchAction.bind(null, id);
  const sealedBatches = batches.filter((batch) => batch.state === "sealed");

  return (
    <>
      <PageHeader
        title={c.name}
        description={`Created ${fmtDateTime(c.created_at)} · cap ${c.daily_cap}/day · follow-ups ${c.max_followups} × ${c.followup_delay_days}d`}
      >
        <StateBadge state={c.state} />
        {c.dry_run ? <Badge tone="violet">dry run</Badge> : null}
      </PageHeader>
      <Flash ok={query.ok} error={query.error} />

      <div className="mb-6 grid gap-4 sm:grid-cols-4">
        <Card title="Members"><p className="text-2xl font-semibold tabular-nums">{members.length}</p></Card>
        <Card title="Sealed batches"><p className="text-2xl font-semibold tabular-nums">{batches.length}</p></Card>
        <Card title="Operations"><p className="text-2xl font-semibold tabular-nums">{operations.length}</p></Card>
        <Card title="Outreach rows"><p className="text-2xl font-semibold tabular-nums">{outreaches.length}</p></Card>
      </div>

      <Card title="Lifecycle actions" className="mb-6">
        <form action={boundAction} className="flex flex-wrap gap-2">
          {LIFECYCLE.map((step) => (
            <SubmitButton key={step.action} name="action" value={step.action} variant="ghost">
              {step.label}
            </SubmitButton>
          ))}
          <span className="mx-1 hidden w-px self-stretch bg-zinc-800 sm:block" />
          <SubmitButton name="action" value="halt" variant="warn">Halt</SubmitButton>
          <SubmitButton name="action" value="resume" variant="ghost">Resume</SubmitButton>
        </form>
        <p className="mt-3 text-xs text-zinc-500">
          Validate and approve apply to the campaign. Preparation and enqueue below always require
          a sealed batch ID.
        </p>
      </Card>

      <div className="mb-6 grid gap-6 xl:grid-cols-2">
        <Card title="Seal a recipient batch">
          <p className="mb-3 text-xs text-zinc-500">
            The batch is immutable. Only checked campaign members can produce outreach rows; no
            action expands the selection to all contacts.
          </p>
          {members.length === 0 ? (
            <EmptyState title="No campaign members" />
          ) : (
            <form action={boundCreateBatch} className="space-y-3">
              <fieldset className="max-h-64 space-y-2 overflow-y-auto rounded border border-zinc-800 p-3">
                <legend className="px-1 text-xs text-zinc-400">Select members</legend>
                {members.map((member) => (
                  <label key={member.id} className="flex gap-2 text-xs text-zinc-300">
                    <input type="checkbox" name="contact_ids" value={member.contact.id} />
                    <span>
                      {member.contact.display_name || "Unnamed contact"}{" "}
                      {member.contact.email ? `<${member.contact.email}>` : ""}
                    </span>
                  </label>
                ))}
              </fieldset>
              <input
                name="selection_note"
                maxLength={500}
                className={inputCls}
                placeholder="Optional selection note"
              />
              <SubmitButton className="w-full">Seal exact selection</SubmitButton>
            </form>
          )}
        </Card>

        <Card title="Preparation and send batch">
          {sealedBatches.length === 0 ? (
            <EmptyState title="Create a sealed batch first" hint="Preparation requires an explicit batch." />
          ) : (
            <form action={boundAction} className="space-y-3">
              <label htmlFor="batch_id" className={labelCls}>Sealed batch</label>
              <select id="batch_id" name="batch_id" required className={inputCls}>
                {sealedBatches.map((batch) => (
                  <option key={batch.id} value={batch.id}>
                    Batch {batch.batch_no} · {batch.selected_count} selected · {batch.attachment_mode}
                  </option>
                ))}
              </select>
              <div className="flex flex-wrap gap-2">
                <SubmitButton name="action" value="start">Prepare selected batch</SubmitButton>
                <SubmitButton name="action" value="enqueue" variant="ghost">Enqueue approved</SubmitButton>
              </div>
              <p className="text-xs text-zinc-500">
                Preparation returns a durable operation. Refreshing reads persisted progress; it
                does not recreate the selection.
              </p>
            </form>
          )}
        </Card>
      </div>

      <Card title="Preparation operations" className="mb-6">
        {operations.length === 0 ? (
          <EmptyState title="No preparation operations yet" />
        ) : (
          <div className="space-y-3">
            {operations.map((operation) => {
              const cancel = cancelOperationAction.bind(null, id, operation.id);
              const retry = retryOperationAction.bind(null, id, operation.id);
              return (
                <div key={operation.id} className="rounded-lg border border-zinc-800 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <StateBadge state={operation.state} />
                      <span className="text-xs text-zinc-400">{operation.current_step || "queued"}</span>
                    </div>
                    <span className="text-xs tabular-nums text-zinc-400">
                      {operation.progress_done}/{operation.progress_total ?? "—"}
                    </span>
                  </div>
                  <p className="mt-1 break-all text-[11px] text-zinc-600">{operation.id}</p>
                  {operation.error_code ? <p className="mt-1 text-xs text-red-300">{operation.error_code}</p> : null}
                  <div className="mt-2 flex gap-2">
                    {["queued", "running"].includes(operation.state) ? (
                      <form action={cancel}><SubmitButton variant="warn">Cancel</SubmitButton></form>
                    ) : null}
                    {operation.state === "failed" ? (
                      <form action={retry}><SubmitButton variant="ghost">Retry unresolved</SubmitButton></form>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title={`Members (${members.length})`}>
          {members.length === 0 ? (
            <EmptyState title="No members" hint="Import contacts, then create the campaign." />
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className={tableCls}>
                <thead><tr><th className={thCls}>Contact</th><th className={thCls}>Title</th><th className={thCls}>Eligibility</th></tr></thead>
                <tbody>
                  {members.map((m) => (
                    <tr key={m.id} className={trCls}>
                      <td className={tdCls}><div className="font-medium text-zinc-200">{m.contact.display_name || "—"}</div><div className="text-xs text-zinc-500">{m.contact.email ?? "redacted"}</div></td>
                      <td className={`${tdCls} text-zinc-400`}>{m.contact.job_title ?? "—"}</td>
                      <td className={tdCls}><StateBadge state={m.eligibility} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title={`Outreach (${outreaches.length})`}>
          {outreaches.length === 0 ? (
            <EmptyState title="No outreach rows yet" hint="They appear after the selected batch is prepared." />
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className={tableCls}>
                <thead><tr><th className={thCls}>State</th><th className={thCls}>Follow-ups</th><th className={thCls}>Next action</th><th className={thCls}>Audit</th></tr></thead>
                <tbody>
                  {outreaches.map((o) => (
                    <tr key={o.id} className={trCls}>
                      <td className={tdCls}><StateBadge state={o.state} /></td>
                      <td className={`${tdCls} tabular-nums`}>{o.followup_count}</td>
                      <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(o.next_action_at)}</td>
                      <td className={tdCls}><Link href={`/outreach/${o.id}`} className="text-emerald-300 hover:underline">chain</Link></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </>
  );
}

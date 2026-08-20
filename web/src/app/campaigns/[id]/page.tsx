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
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import { campaignAction } from "@/lib/actions";
import { ApiError, apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { CampaignDetailPayload } from "@/lib/types";

const LIFECYCLE: Array<{ action: string; label: string; hint: string }> = [
  { action: "validate", label: "Validate eligibility", hint: "policy check per member" },
  { action: "approve", label: "Approve", hint: "locks the policy snapshot" },
  { action: "start", label: "Start & draft", hint: "generates drafts (agent or deterministic)" },
  { action: "enqueue", label: "Enqueue approved", hint: "send jobs enter the queue" },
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
  const { campaign: c, members, outreaches } = data;
  const boundAction = campaignAction.bind(null, id);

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

      <Card title="Lifecycle actions" className="mb-6">
        <form action={boundAction} className="flex flex-wrap gap-2">
          {LIFECYCLE.map((step) => (
            <SubmitButton key={step.action} name="action" value={step.action} variant="ghost">
              {step.label}
            </SubmitButton>
          ))}
          <span className="mx-1 hidden w-px self-stretch bg-zinc-800 sm:block" />
          <SubmitButton name="action" value="halt" variant="warn">
            Halt
          </SubmitButton>
          <SubmitButton name="action" value="resume" variant="ghost">
            Resume
          </SubmitButton>
        </form>
        <p className="mt-3 text-xs text-zinc-500">
          {LIFECYCLE.map((s) => `${s.label} — ${s.hint}`).join(" · ")}. Halt/resume toggles a
          campaign-scoped safety control enforced in the send gate.
        </p>
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title={`Members (${members.length})`}>
          {members.length === 0 ? (
            <EmptyState title="No members" hint="Import contacts, then create the campaign." />
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Contact</th>
                    <th className={thCls}>Title</th>
                    <th className={thCls}>Eligibility</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map((m) => (
                    <tr key={m.id} className={trCls}>
                      <td className={tdCls}>
                        <div className="font-medium text-zinc-200">
                          {m.contact.display_name || "—"}
                        </div>
                        <div className="text-xs text-zinc-500">{m.contact.email ?? "redacted"}</div>
                      </td>
                      <td className={`${tdCls} text-zinc-400`}>{m.contact.job_title ?? "—"}</td>
                      <td className={tdCls}>
                        <StateBadge state={m.eligibility} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title={`Outreach (${outreaches.length})`}>
          {outreaches.length === 0 ? (
            <EmptyState
              title="No outreach rows yet"
              hint="They appear after the campaign is started."
            />
          ) : (
            <div className="max-h-[480px] overflow-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>State</th>
                    <th className={thCls}>Follow-ups</th>
                    <th className={thCls}>Next action</th>
                    <th className={thCls}>Audit</th>
                  </tr>
                </thead>
                <tbody>
                  {outreaches.map((o) => (
                    <tr key={o.id} className={trCls}>
                      <td className={tdCls}>
                        <StateBadge state={o.state} />
                      </td>
                      <td className={`${tdCls} tabular-nums`}>{o.followup_count}</td>
                      <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(o.next_action_at)}</td>
                      <td className={tdCls}>
                        <Link
                          href={`/outreach/${o.id}`}
                          className="text-emerald-300 hover:underline"
                        >
                          chain
                        </Link>
                      </td>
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

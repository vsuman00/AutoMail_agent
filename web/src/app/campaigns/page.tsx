import Link from "next/link";

import { SubmitButton } from "@/components/forms";
import {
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
import { createCampaignAction } from "@/lib/actions";
import { apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { CampaignsPayload } from "@/lib/types";

export default async function CampaignsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const data = await apiGet<CampaignsPayload>("/api/v1/campaigns");

  return (
    <>
      <PageHeader
        title="Campaigns"
        description="Lifecycle: draft → validate → approve → select a sealed batch → review → enqueue."
      />
      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <Card title={`All campaigns (${data.campaigns.length})`}>
          {data.campaigns.length === 0 ? (
            <EmptyState title="No campaigns yet" hint="Create one from the form on the right." />
          ) : (
            <div className="overflow-x-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Name</th>
                    <th className={thCls}>State</th>
                    <th className={thCls}>Cap/day</th>
                    <th className={thCls}>Follow-ups</th>
                    <th className={thCls}>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {data.campaigns.map((c) => (
                    <tr key={c.id} className={trCls}>
                      <td className={tdCls}>
                        <Link
                          href={`/campaigns/${c.id}`}
                          className="font-medium text-emerald-300 hover:underline"
                        >
                          {c.name}
                        </Link>
                        {c.dry_run ? (
                          <span className="ml-2 text-xs text-zinc-500">(dry run)</span>
                        ) : null}
                      </td>
                      <td className={tdCls}>
                        <StateBadge state={c.state} />
                      </td>
                      <td className={`${tdCls} tabular-nums`}>{c.daily_cap}</td>
                      <td className={`${tdCls} tabular-nums`}>
                        {c.max_followups} × {c.followup_delay_days}d
                      </td>
                      <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(c.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="New campaign">
          <form action={createCampaignAction} className="space-y-4">
            <div>
              <label htmlFor="name" className={labelCls}>
                Name
              </label>
              <input
                id="name"
                name="name"
                required
                maxLength={200}
                placeholder="Q3 backend recruiters"
                className={inputCls}
              />
            </div>
            <div>
              <label htmlFor="template_version_id" className={labelCls}>
                Template version (active, lint-passed)
              </label>
              <select id="template_version_id" name="template_version_id" required className={inputCls}>
                {data.templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.template_name} · v{t.version_no}
                  </option>
                ))}
              </select>
              {data.templates.length === 0 ? (
                <p className="mt-1 text-xs text-amber-300">
                  No usable template versions — run <code>scripts/seed_dev.py</code> first.
                </p>
              ) : null}
            </div>
            <div>
              <label htmlFor="sending_identity_id" className={labelCls}>
                Sending identity
              </label>
              <select
                id="sending_identity_id"
                name="sending_identity_id"
                required
                className={inputCls}
              >
                {data.identities.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.display_name}
                    {i.email ? ` <${i.email}>` : ""} ({i.health})
                  </option>
                ))}
              </select>
            </div>
            <p className="text-xs text-amber-300">
              Select the exact campaign members now. A sealed send batch is selected separately
              before starting.
            </p>
            <fieldset className="max-h-56 space-y-2 overflow-y-auto rounded border border-zinc-800 p-3">
              <legend className="px-1 text-xs text-zinc-400">
                Recipients ({data.contacts.length})
              </legend>
              {data.contacts.length === 0 ? (
                <p className="text-xs text-amber-300">Import contacts before creating a campaign.</p>
              ) : (
                data.contacts.map((contact) => (
                  <label key={contact.id} className="flex gap-2 text-xs text-zinc-300">
                    <input type="checkbox" name="contact_ids" value={contact.id} />
                    <span>
                      {contact.display_name || "Unnamed contact"}
                      {contact.email ? ` <${contact.email}>` : ""}
                    </span>
                  </label>
                ))
              )}
            </fieldset>
            <SubmitButton className="w-full">Create campaign</SubmitButton>
          </form>
        </Card>
      </div>
    </>
  );
}

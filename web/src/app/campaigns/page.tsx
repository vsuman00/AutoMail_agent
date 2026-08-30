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
    <div className="space-y-6">
      <PageHeader
        title="Outreach Campaigns"
        description="Lifecycle: Draft → Validate Eligibility → Approve → Select Sealed Batch → Review Drafts → Enqueue for Send."
      />
      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        {/* Campaign List */}
        <Card title={`Active & Historical Campaigns (${data.campaigns.length})`}>
          {data.campaigns.length === 0 ? (
            <EmptyState
              title="No campaigns created yet"
              hint="Use the form on the right to configure and launch your first recruiter outreach campaign."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Campaign Name</th>
                    <th className={thCls}>Status</th>
                    <th className={thCls}>Daily Cap</th>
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
                          className="font-semibold text-white transition-colors hover:text-[#faff69]"
                        >
                          {c.name}
                        </Link>
                        {c.dry_run ? (
                          <span className="ml-2 text-xs font-mono text-zinc-500">(dry-run)</span>
                        ) : null}
                      </td>
                      <td className={tdCls}>
                        <StateBadge state={c.state} />
                      </td>
                      <td className={`${tdCls} font-mono tabular-nums text-zinc-300`}>
                        {c.daily_cap}/day
                      </td>
                      <td className={`${tdCls} font-mono tabular-nums text-zinc-300`}>
                        {c.max_followups} × {c.followup_delay_days}d
                      </td>
                      <td className={`${tdCls} font-mono text-xs text-zinc-500`}>
                        {fmtDateTime(c.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {/* Create Campaign Card */}
        <Card title="New Campaign" subtitle="Configure batch settings & select recipients">
          <form action={createCampaignAction} className="space-y-4">
            <div>
              <label htmlFor="name" className={labelCls}>
                Campaign Name
              </label>
              <input
                id="name"
                name="name"
                required
                maxLength={200}
                placeholder="e.g. Q3 Principal Engineer Outreach"
                className={inputCls}
              />
            </div>

            <div>
              <label htmlFor="template_version_id" className={labelCls}>
                Active Template Version
              </label>
              <select id="template_version_id" name="template_version_id" required className={inputCls}>
                {data.templates.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.template_name} · v{t.version_no}
                  </option>
                ))}
              </select>
              {data.templates.length === 0 ? (
                <p className="mt-1 text-xs text-amber-400">
                  No usable template versions found. Run <code>scripts/seed_dev.py</code> first.
                </p>
              ) : null}
            </div>

            <div>
              <label htmlFor="sending_identity_id" className={labelCls}>
                Sending Identity
              </label>
              <select
                id="sending_identity_id"
                name="sending_identity_id"
                required
                className={inputCls}
              >
                {data.identities.filter((i) => i.health === "healthy").map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.display_name} {i.email ? `<${i.email}>` : ""} ({i.health})
                  </option>
                ))}
              </select>
              {data.identities.every((identity) => identity.health !== "healthy") ? (
                <p className="mt-1 text-xs text-amber-400">
                  No sender is ready. Add an identity and connect the matching Gmail
                  account in Settings.
                </p>
              ) : null}
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className={labelCls}>
                  Target Contacts ({data.contacts.length})
                </label>
                <span className="text-[11px] text-zinc-500">Select batch members</span>
              </div>
              <fieldset className="max-h-52 space-y-2 overflow-y-auto rounded-lg border border-[#262626] bg-[#0d0d0d] p-3">
                {data.contacts.length === 0 ? (
                  <p className="text-xs text-amber-400">Please import contacts before launching a campaign.</p>
                ) : (
                  data.contacts.map((contact) => (
                    <label
                      key={contact.id}
                      className="flex items-center gap-2.5 rounded px-2 py-1 text-xs text-zinc-300 hover:bg-[#1a1a1a] transition-colors cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        name="contact_ids"
                        value={contact.id}
                        className="rounded border-[#333333] bg-[#121212] text-[#faff69] focus:ring-0"
                      />
                      <span>
                        <strong className="text-white font-medium">{contact.display_name || "Unnamed"}</strong>{" "}
                        <span className="text-zinc-500 font-mono text-[11px]">{contact.email ? `<${contact.email}>` : ""}</span>
                      </span>
                    </label>
                  ))
                )}
              </fieldset>
            </div>

            <SubmitButton variant="primary" className="w-full">
              Create Campaign
            </SubmitButton>
          </form>
        </Card>
      </div>
    </div>
  );
}

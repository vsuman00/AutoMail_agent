import Link from "next/link";

import {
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
import { apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { DraftQueueItem } from "@/lib/types";

export default async function DraftsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const { items } = await apiGet<{ items: DraftQueueItem[] }>("/api/v1/drafts");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review Queue"
        description="Every message requires explicit operator approval before it is eligible to enter the send queue. Approval binds the cryptographic content hash for 14 days."
      >
        <div className="text-xs font-semibold text-zinc-400">
          Pending in Queue:{" "}
          <span className="text-white font-mono">{items.length}</span>
        </div>
      </PageHeader>

      <Flash ok={params.ok} error={params.error} />

      <Card>
        {items.length === 0 ? (
          <EmptyState
            title="Review queue is clear"
            hint="No drafts currently waiting for human approval. Start a campaign or import new contacts to populate the queue."
            action={
              <Link
                href="/campaigns"
                className="inline-flex items-center justify-center rounded-lg bg-[#faff69] px-4 py-2 text-xs font-bold text-black transition-all hover:bg-[#e6eb52]"
              >
                Go to Campaigns →
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className={tableCls}>
              <thead>
                <tr>
                  <th className={thCls}>Recipient</th>
                  <th className={thCls}>Subject Line</th>
                  <th className={thCls}>Outreach State</th>
                  <th className={thCls}>QA Status</th>
                  <th className={thCls}>Created</th>
                  <th className={`${thCls} text-right`}>Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map(({ draft, outreach, contact, subject }) => (
                  <tr key={draft.id} className={trCls}>
                    <td className={tdCls}>
                      <div className="font-semibold text-white">
                        {contact.display_name || "—"}
                      </div>
                      <div className="font-mono text-xs text-zinc-500">
                        {contact.email ?? "redacted"}
                      </div>
                    </td>
                    <td className={tdCls}>
                      <Link
                        href={`/drafts/${draft.id}`}
                        className="font-medium text-zinc-200 transition-colors hover:text-[#faff69]"
                      >
                        {subject}
                      </Link>
                    </td>
                    <td className={tdCls}>
                      <StateBadge state={outreach.state} />
                    </td>
                    <td className={tdCls}>
                      <StateBadge state={draft.qa_status} />
                    </td>
                    <td className={`${tdCls} font-mono text-xs text-zinc-500`}>
                      {fmtDateTime(draft.created_at)}
                    </td>
                    <td className={`${tdCls} text-right`}>
                      <Link
                        href={`/drafts/${draft.id}`}
                        className="inline-flex items-center justify-center rounded-lg border border-[#333333] bg-[#1a1a1a] px-3 py-1.5 text-xs font-semibold text-zinc-200 transition-all hover:bg-[#262626] hover:border-zinc-500"
                      >
                        Review Draft →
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
  );
}

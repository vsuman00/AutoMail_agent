import Link from "next/link";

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
    <>
      <PageHeader
        title="Review queue"
        description="Drafts awaiting a human decision. Approval binds the content hash and expires in 14 days; nothing sends without it."
      />
      <Flash ok={params.ok} error={params.error} />

      <Card>
        {items.length === 0 ? (
          <EmptyState
            title="Queue is clear"
            hint="Drafts appear here when a started campaign produces them."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className={tableCls}>
              <thead>
                <tr>
                  <th className={thCls}>Recipient</th>
                  <th className={thCls}>Subject</th>
                  <th className={thCls}>Outreach</th>
                  <th className={thCls}>QA</th>
                  <th className={thCls}>Origin</th>
                  <th className={thCls}>Created</th>
                </tr>
              </thead>
              <tbody>
                {items.map(({ draft, outreach, contact, subject }) => (
                  <tr key={draft.id} className={trCls}>
                    <td className={tdCls}>
                      <div className="font-medium text-zinc-200">{contact.display_name || "—"}</div>
                      <div className="text-xs text-zinc-500">{contact.email ?? "redacted"}</div>
                    </td>
                    <td className={tdCls}>
                      <Link
                        href={`/drafts/${draft.id}`}
                        className="text-emerald-300 hover:underline"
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
                    <td className={tdCls}>
                      <Badge tone={draft.origin === "agent" ? "violet" : "zinc"}>{draft.origin}</Badge>
                    </td>
                    <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(draft.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

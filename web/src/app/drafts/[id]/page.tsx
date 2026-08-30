import { notFound } from "next/navigation";
import Link from "next/link";

import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  Flash,
  inputCls,
  labelCls,
  PageHeader,
  StateBadge,
} from "@/components/ui";
import { draftDecisionAction } from "@/lib/actions";
import { ApiError, apiGet } from "@/lib/api";
import { fmtDate, fmtDateTime } from "@/lib/format";
import type { DraftDetail } from "@/lib/types";

export default async function DraftDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const { id } = await params;
  const query = await searchParams;
  let data: DraftDetail;
  try {
    data = await apiGet<DraftDetail>(`/api/v1/drafts/${id}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  const { draft, outreach, contact, subject, body, claims, decided } = data;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-zinc-500">
        <Link href="/drafts" className="hover:text-zinc-300 transition-colors">
          ← Back to Review Queue
        </Link>
      </div>

      <PageHeader
        title="Review Message Draft"
        description={
          decided
            ? `Decision recorded: ${decided.decision.toUpperCase()} by ${decided.decided_by} (expires ${fmtDate(decided.expires_at)})`
            : "Review the compiled email message and verify claim grounding before approving it for the send queue."
        }
      >
        <StateBadge state={outreach.state} />
        <StateBadge state={draft.qa_status} />
        <Badge tone={draft.origin === "agent" ? "violet" : "zinc"}>{draft.origin}</Badge>
      </PageHeader>

      <Flash ok={query.ok} error={query.error} />

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        {/* Main Email Content */}
        <div className="space-y-6">
          {/* Recipient Context */}
          <Card title="Recipient & Binding">
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-zinc-500">Recipient</dt>
                <dd className="font-medium text-white mt-0.5">
                  {contact.display_name || "—"} <span className="font-mono text-xs text-zinc-400">({contact.email ?? "redacted"})</span>
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-zinc-500">Role / Title</dt>
                <dd className="font-medium text-zinc-200 mt-0.5">{contact.job_title ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-zinc-500">Source</dt>
                <dd className="text-zinc-300 mt-0.5">
                  {contact.source_reference} <span className="text-xs text-zinc-500">· {fmtDate(contact.source_collected_at)}</span>
                </dd>
              </div>
              <div>
                <dt className="text-xs font-semibold uppercase tracking-wider text-zinc-500">Content Hash</dt>
                <dd className="font-mono text-xs text-zinc-400 mt-0.5">{draft.content_hash.slice(0, 24)}…</dd>
              </div>
            </dl>
            {draft.warnings.length > 0 ? (
              <div className="mt-4 rounded-lg border border-amber-800/50 bg-amber-950/30 p-3 text-xs text-amber-200">
                <span className="font-semibold">Quality Advisory:</span> {draft.warnings.join(", ")}
              </div>
            ) : null}
          </Card>

          {/* Email Preview */}
          <div className="rounded-xl border border-[#262626] bg-[#141414] overflow-hidden shadow-sm">
            <div className="border-b border-[#262626] bg-[#111111] px-6 py-4">
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500 mb-1">Subject</div>
              <div className="text-base font-bold text-white tracking-tight">{subject}</div>
            </div>
            <div className="p-6">
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-500 mb-3">Rendered Body</div>
              <div className="rounded-lg border border-[#222222] bg-[#0d0d0d] p-5 font-sans text-sm leading-relaxed text-zinc-200 whitespace-pre-wrap selection:bg-[#faff69] selection:text-black">
                {body}
              </div>
            </div>
          </div>
        </div>

        {/* Action Panel & Claims */}
        <div className="space-y-6">
          <Card title="Operator Decision">
            {decided ? (
              <div className="space-y-3 text-sm">
                <div className="flex items-center gap-2">
                  <StateBadge state={decided.decision === "approved" ? "APPROVED" : "REJECTED"} />
                  <span className="text-xs text-zinc-400">by {decided.decided_by}</span>
                </div>
                <div className="text-xs text-zinc-500 font-mono">
                  Expires: {fmtDateTime(decided.expires_at)}
                </div>
                {decided.note && (
                  <div className="rounded-md border border-[#2a2a2a] bg-[#0d0d0d] p-2.5 text-xs text-zinc-300">
                    <span className="font-semibold text-zinc-400">Note:</span> {decided.note}
                  </div>
                )}
              </div>
            ) : (
              <form action={draftDecisionAction.bind(null, id)} className="space-y-4">
                <div>
                  <label htmlFor="note" className={labelCls}>
                    Decision Note (Optional)
                  </label>
                  <input
                    id="note"
                    name="note"
                    className={inputCls}
                    placeholder="e.g. Tone verified, approved"
                  />
                </div>
                <div className="flex flex-col gap-2 sm:flex-row">
                  <SubmitButton name="decision" value="approved" variant="primary" className="flex-1">
                    Approve Draft
                  </SubmitButton>
                  <SubmitButton name="decision" value="rejected" variant="danger" className="flex-1">
                    Reject
                  </SubmitButton>
                </div>
              </form>
            )}
          </Card>

          <Card title={`Verified Claims (${claims.length})`} subtitle="Facts bounded to this message">
            {claims.length === 0 ? (
              <p className="text-xs text-zinc-500">No external claims referenced in this message.</p>
            ) : (
              <ul className="space-y-3 divide-y divide-[#222222]/80">
                {claims.map((claim) => (
                  <li key={claim.id} className="pt-3 first:pt-0 text-xs space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone={claim.hard_gated ? "amber" : "zinc"}>{claim.claim_type}</Badge>
                      {claim.verified_by_user ? (
                        <Badge tone="green" dot>Verified</Badge>
                      ) : (
                        <Badge tone="red" dot>Unverified</Badge>
                      )}
                    </div>
                    <p className="font-medium text-zinc-200 leading-relaxed">{claim.claim_text}</p>
                    <p className="text-[10px] text-zinc-500">Source: {claim.source}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

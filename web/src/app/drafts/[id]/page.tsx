import { notFound } from "next/navigation";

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
    <>
      <PageHeader
        title="Review draft"
        description={
          decided
            ? `Decision: ${decided.decision} by ${decided.decided_by} — expires ${fmtDate(decided.expires_at)}`
            : "Approve binds the content hash (14-day expiry). Reject sends the outreach back for regeneration."
        }
      >
        <StateBadge state={outreach.state} />
        <StateBadge state={draft.qa_status} />
        <Badge tone={draft.origin === "agent" ? "violet" : "zinc"}>{draft.origin}</Badge>
      </PageHeader>
      <Flash ok={query.ok} error={query.error} />

      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="space-y-6">
          <Card>
            <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs uppercase tracking-wide text-zinc-500">To</dt>
                <dd className="text-zinc-200">
                  {contact.display_name || "—"} &lt;{contact.email ?? "redacted"}&gt;
                </dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-zinc-500">Title</dt>
                <dd className="text-zinc-200">{contact.job_title ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-zinc-500">Source</dt>
                <dd className="text-zinc-200">
                  {contact.source_reference} · collected {fmtDate(contact.source_collected_at)}
                </dd>
              </div>
              <div>
                <dt className="text-xs uppercase tracking-wide text-zinc-500">Content hash</dt>
                <dd className="font-mono text-xs text-zinc-400">{draft.content_hash.slice(0, 20)}…</dd>
              </div>
            </dl>
            {draft.warnings.length > 0 ? (
              <p className="mt-3 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm text-amber-300">
                Warnings: {draft.warnings.join(", ")}
              </p>
            ) : null}
          </Card>

          <Card title="Subject">
            <p className="text-zinc-100">{subject}</p>
          </Card>

          <Card title="Body">
            <pre className="whitespace-pre-wrap rounded-lg bg-zinc-950 p-4 font-sans text-sm leading-relaxed text-zinc-200">
              {body}
            </pre>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Decision">
            {decided ? (
              <div className="space-y-2 text-sm text-zinc-300">
                <StateBadge state={decided.decision === "approved" ? "APPROVED" : "REJECTED"} />
                <p>
                  by <span className="text-zinc-400">{decided.decided_by}</span>
                </p>
                <p className="text-xs text-zinc-500">
                  expires {fmtDateTime(decided.expires_at)}
                  {decided.note ? ` · note: ${decided.note}` : ""}
                </p>
              </div>
            ) : (
              <form action={draftDecisionAction.bind(null, id)} className="space-y-3">
                <div>
                  <label htmlFor="note" className={labelCls}>
                    Note (optional)
                  </label>
                  <input id="note" name="note" className={inputCls} placeholder="reason / context" />
                </div>
                <div className="flex gap-2">
                  <SubmitButton name="decision" value="approved" className="flex-1">
                    Approve
                  </SubmitButton>
                  <SubmitButton name="decision" value="rejected" variant="danger" className="flex-1">
                    Reject
                  </SubmitButton>
                </div>
              </form>
            )}
          </Card>

          <Card title={`Claims used (${claims.length})`}>
            {claims.length === 0 ? (
              <p className="text-sm text-zinc-500">No claims referenced.</p>
            ) : (
              <ul className="space-y-3">
                {claims.map((claim) => (
                  <li key={claim.id} className="text-sm">
                    <div className="mb-1 flex items-center gap-2">
                      <Badge tone={claim.hard_gated ? "amber" : "zinc"}>{claim.claim_type}</Badge>
                      {claim.verified_by_user ? (
                        <Badge tone="green">verified</Badge>
                      ) : (
                        <Badge tone="red">unverified</Badge>
                      )}
                    </div>
                    <p className="text-zinc-300">{claim.claim_text}</p>
                    <p className="text-xs text-zinc-600">source: {claim.source}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

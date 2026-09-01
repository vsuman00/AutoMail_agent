import { notFound } from "next/navigation";

import {
  Badge,
  Card,
  EmptyState,
  PageHeader,
  StateBadge,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import { ApiError, apiGet } from "@/lib/api";
import { fmtDateTime, shortId } from "@/lib/format";
import type { OutreachAuditPayload } from "@/lib/types";

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export default async function OutreachAuditPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  if (!UUID_PATTERN.test(id)) notFound();
  let data: OutreachAuditPayload;
  try {
    data = await apiGet<OutreachAuditPayload>(`/api/v1/outreach/${id}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  const { outreach, chain, attempts, delivery_events: deliveryEvents } = data;

  return (
    <>
      <PageHeader
        title="Outreach audit trail"
        description={`The full correlation chain for outreach ${shortId(outreach.id)} — every policy decision, state change, and provider event (ARCH §21).`}
      >
        <StateBadge state={outreach.state} />
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Details">
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">RFC message id</dt>
              <dd className="font-mono text-xs text-zinc-300">{outreach.rfc_message_id}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Thread</dt>
              <dd className="font-mono text-xs text-zinc-300">{outreach.thread_id ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Follow-ups sent</dt>
              <dd className="tabular-nums text-zinc-300">{outreach.followup_count}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Next action</dt>
              <dd className="text-zinc-300">{fmtDateTime(outreach.next_action_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Created</dt>
              <dd className="text-zinc-300">{fmtDateTime(outreach.created_at)}</dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Version</dt>
              <dd className="tabular-nums text-zinc-300">{outreach.version}</dd>
            </div>
          </dl>
        </Card>

        <Card title={`Send attempts (${attempts.length})`}>
          {attempts.length === 0 ? (
            <EmptyState title="No send attempts yet" />
          ) : (
            <table className={tableCls}>
              <thead>
                <tr>
                  <th className={thCls}>Stage</th>
                  <th className={thCls}>Result</th>
                  <th className={thCls}>Error</th>
                  <th className={thCls}>At</th>
                </tr>
              </thead>
              <tbody>
                {attempts.map((a) => (
                  <tr key={a.id} className={trCls}>
                    <td className={tdCls}>{a.stage}</td>
                    <td className={tdCls}>
                      {a.result ? <StateBadge state={a.result} /> : <Badge>pending</Badge>}
                    </td>
                    <td className={`${tdCls} text-zinc-500`}>{a.error_class ?? "—"}</td>
                    <td className={`${tdCls} text-zinc-500`}>{fmtDateTime(a.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      <Card title={`Provider delivery events (${deliveryEvents.length})`} className="mt-6">
        {deliveryEvents.length === 0 ? (
          <EmptyState title="No provider delivery events yet" />
        ) : (
          <table className={tableCls}>
            <thead>
              <tr>
                <th className={thCls}>Event</th>
                <th className={thCls}>Provider</th>
                <th className={thCls}>External key</th>
                <th className={thCls}>Reference</th>
                <th className={thCls}>At</th>
              </tr>
            </thead>
            <tbody>
              {deliveryEvents.map((event) => (
                <tr key={event.id} className={trCls}>
                  <td className={tdCls}><StateBadge state={event.kind} /></td>
                  <td className={tdCls}>{event.provider}</td>
                  <td className={`${tdCls} font-mono text-xs text-zinc-400`}>
                    {event.external_key}
                  </td>
                  <td className={`${tdCls} font-mono text-xs text-zinc-500`}>
                    {event.raw_ref ?? "—"}
                  </td>
                  <td className={`${tdCls} text-zinc-500`}>
                    {fmtDateTime(event.occurred_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card title={`Audit chain (${chain.length} events)`} className="mt-6">
        {chain.length === 0 ? (
          <EmptyState title="No audit events reference this outreach" />
        ) : (
          <ol className="relative space-y-3 border-l border-zinc-800 pl-5">
            {chain.map((event) => (
              <li key={event.id} className="relative">
                <span
                  aria-hidden
                  className="absolute -left-[26px] top-1.5 h-2.5 w-2.5 rounded-full bg-emerald-500/60 ring-4 ring-zinc-950"
                />
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-zinc-200">{event.action}</span>
                  <Badge>{event.actor}</Badge>
                  <span className="text-xs text-zinc-500">{fmtDateTime(event.created_at)}</span>
                </div>
                <div className="mt-0.5 text-xs text-zinc-500">
                  {event.entity_type} {shortId(event.entity_id)}
                  {Object.keys(event.detail).length > 0 ? (
                    <span className="ml-2 font-mono text-zinc-600">
                      {JSON.stringify(event.detail)}
                    </span>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </>
  );
}

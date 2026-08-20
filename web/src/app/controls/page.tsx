import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  EmptyState,
  Flash,
  inputCls,
  labelCls,
  PageHeader,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import {
  haltAction,
  replayDlqAction,
  resolvePausedAction,
  resumeAction,
} from "@/lib/actions";
import { apiGet } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { ControlsState } from "@/lib/types";

export default async function ControlsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const data = await apiGet<ControlsState>("/api/v1/controls");
  const globalHalt = data.controls.find((c) => c.scope === "global" && c.halted);

  return (
    <>
      <PageHeader
        title="Safety controls"
        description="Halts are enforced in the send gate — a halted scope cannot send. Global resume requires typing RESUME and is refused while a restore recovery is unconfirmed."
      />
      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card
          title={
            <span className="flex items-center gap-2">
              Kill switches
              {globalHalt ? <Badge tone="red">global halt active</Badge> : null}
            </span>
          }
        >
          {data.controls.length === 0 ? (
            <p className="text-sm text-zinc-500">No safety control rows yet — the gate is clear.</p>
          ) : (
            <table className={`${tableCls} mb-4`}>
              <thead>
                <tr>
                  <th className={thCls}>Scope</th>
                  <th className={thCls}>State</th>
                  <th className={thCls}>Reason</th>
                  <th className={thCls}>Set</th>
                </tr>
              </thead>
              <tbody>
                {data.controls.map((c) => (
                  <tr key={c.id} className={trCls}>
                    <td className={tdCls}>
                      {c.scope}
                      {c.scope_id ? (
                        <span className="ml-1 font-mono text-xs text-zinc-500">
                          {c.scope_id.slice(0, 8)}…
                        </span>
                      ) : null}
                    </td>
                    <td className={tdCls}>
                      {c.halted ? <Badge tone="red">halted</Badge> : <Badge tone="green">clear</Badge>}
                    </td>
                    <td className={`${tdCls} max-w-48`}>{c.reason || "—"}</td>
                    <td className={`${tdCls} text-xs text-zinc-500`}>
                      {c.set_by} · {fmtDateTime(c.set_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <div className="grid gap-4 border-t border-zinc-800 pt-4 sm:grid-cols-2">
            <form action={haltAction} className="space-y-2">
              <div className={labelCls}>Halt</div>
              <select name="scope" className={inputCls} defaultValue="global">
                <option value="global">global</option>
                <option value="identity">identity</option>
                <option value="campaign">campaign</option>
              </select>
              <input
                name="scope_id"
                placeholder="scope id (identity/campaign only)"
                className={`${inputCls} font-mono text-xs`}
              />
              <input name="reason" placeholder="reason" className={inputCls} />
              <SubmitButton variant="danger" className="w-full">
                Halt sending
              </SubmitButton>
            </form>
            <form action={resumeAction} className="space-y-2">
              <div className={labelCls}>Resume</div>
              <select name="scope" className={inputCls} defaultValue="global">
                <option value="global">global</option>
                <option value="identity">identity</option>
                <option value="campaign">campaign</option>
              </select>
              <input
                name="scope_id"
                placeholder="scope id (identity/campaign only)"
                className={`${inputCls} font-mono text-xs`}
              />
              <input name="confirm" placeholder="type RESUME" className={inputCls} />
              <SubmitButton variant="primary" className="w-full">
                Resume sending
              </SubmitButton>
            </form>
          </div>
        </Card>

        <Card title={`Sending identities (${data.identities.length})`}>
          {data.identities.length === 0 ? (
            <EmptyState title="No identities" hint="Run scripts/seed_dev.py to create one." />
          ) : (
            <ul className="space-y-3">
              {data.identities.map((i) => (
                <li key={i.id} className="rounded-lg border border-zinc-800 p-3 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-zinc-200">{i.display_name}</span>
                    <Badge
                      tone={
                        i.health === "healthy"
                          ? "green"
                          : i.health === "halted"
                            ? "red"
                            : "amber"
                      }
                    >
                      {i.health}
                    </Badge>
                  </div>
                  <div className="mt-1 text-xs text-zinc-500">
                    {i.email ?? "redacted"} · first send {fmtDateTime(i.first_send_at)}
                    {i.daily_cap_override ? ` · cap ${i.daily_cap_override}/day` : ""}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title={`Paused threads (${data.paused.length})`}>
          {data.paused.length === 0 ? (
            <EmptyState title="No threads awaiting review" />
          ) : (
            <ul className="space-y-4">
              {data.paused.map((t) => (
                <li key={t.id} className="rounded-lg border border-zinc-800 p-4">
                  <div className="mb-2 flex items-center gap-2 text-xs text-zinc-500">
                    <Badge tone="amber">paused_review</Badge>
                    <span className="font-mono">{t.provider_thread_id}</span>
                    <span>{fmtDateTime(t.created_at)}</span>
                  </div>
                  {t.latest_inbound ? (
                    <p className="mb-3 text-sm text-zinc-400">
                      latest inbound: {t.latest_inbound.classification ?? "unclassified"}
                      {t.latest_inbound.classification_confidence != null
                        ? ` (${(t.latest_inbound.classification_confidence * 100).toFixed(0)}% conf.)`
                        : ""}{" "}
                      · {fmtDateTime(t.latest_inbound.received_at)}
                    </p>
                  ) : (
                    <p className="mb-3 text-sm text-zinc-500">no inbound message recorded</p>
                  )}
                  <form action={resolvePausedAction.bind(null, t.id)} className="flex flex-wrap gap-1.5">
                    {t.outreach_id ? (
                      <>
                        <SubmitButton name="action" value="mark_replied" variant="primary" className="px-2 py-1 text-xs">
                          Confirm reply
                        </SubmitButton>
                        <SubmitButton name="action" value="mark_unsubscribe" variant="danger" className="px-2 py-1 text-xs">
                          Confirm unsubscribe
                        </SubmitButton>
                      </>
                    ) : null}
                    <SubmitButton name="action" value="ignore" variant="ghost" className="px-2 py-1 text-xs">
                      Ignore (close)
                    </SubmitButton>
                  </form>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title={`Dead-letter queue (${data.dlq.length} open)`}>
          {data.dlq.length === 0 ? (
            <EmptyState title="DLQ is empty" />
          ) : (
            <ul className="space-y-4">
              {data.dlq.map((item) => (
                <li key={item.id} className="rounded-lg border border-zinc-800 p-4">
                  <div className="mb-1 flex items-center gap-2">
                    <Badge tone="red">{item.queue}</Badge>
                    <span className="text-xs text-zinc-500">
                      {item.attempts} attempts · {fmtDateTime(item.first_failed_at)}
                    </span>
                  </div>
                  <p className="text-sm text-zinc-300">{item.error_class}</p>
                  {item.redacted_detail ? (
                    <p className="mt-1 text-xs text-zinc-500">{item.redacted_detail}</p>
                  ) : null}
                  {item.suggested_action ? (
                    <p className="mt-1 text-xs text-zinc-500">suggested: {item.suggested_action}</p>
                  ) : null}
                  <form action={replayDlqAction.bind(null, item.id)} className="mt-3">
                    <SubmitButton variant="ghost" className="px-2 py-1 text-xs">
                      Replay (re-enters policy)
                    </SubmitButton>
                  </form>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}


import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  EmptyState,
  Flash,
  inputCls,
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
  const globalHalt = data.controls.find(
    (c) => c.scope === "global" && c.halted,
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="Safety Controls & Circuit Breakers"
        description="Transactional safety gates. Active halts instantly prevent any outbound send. Resuming requires explicit confirmation and verified recovery status."
      >
        {globalHalt && (
          <Badge tone="red" dot>
            Global Emergency Halt Active
          </Badge>
        )}
      </PageHeader>

      <Flash ok={params.ok} error={params.error} />

      <div className="grid gap-8 lg:grid-cols-2">
        {/* Kill Switches & Halts */}
        <Card
          title="Circuit Breakers & Halts"
          subtitle="Enforced at send-gate boundary"
        >
          {data.controls.length === 0 ? (
            <p className="text-xs text-zinc-400 mb-4">
              No active kill switch rows. All sending scopes are operational.
            </p>
          ) : (
            <div className="overflow-x-auto mb-6">
              <table className={tableCls}>
                <thead>
                  <tr>
                    <th className={thCls}>Scope</th>
                    <th className={thCls}>State</th>
                    <th className={thCls}>Reason</th>
                    <th className={thCls}>Set By</th>
                  </tr>
                </thead>
                <tbody>
                  {data.controls.map((c) => (
                    <tr key={c.id} className={trCls}>
                      <td className={tdCls}>
                        <span className="font-semibold text-white">
                          {c.scope}
                        </span>
                        {c.scope_id ? (
                          <span className="ml-1 font-mono text-xs text-zinc-500">
                            ({c.scope_id.slice(0, 8)}…)
                          </span>
                        ) : null}
                      </td>
                      <td className={tdCls}>
                        {c.halted ? (
                          <Badge tone="red" dot>
                            Halted
                          </Badge>
                        ) : (
                          <Badge tone="green" dot>
                            Clear
                          </Badge>
                        )}
                      </td>
                      <td className={`${tdCls} max-w-48 text-xs text-zinc-300`}>
                        {c.reason || "—"}
                      </td>
                      <td
                        className={`${tdCls} font-mono text-[11px] text-zinc-500`}
                      >
                        {c.set_by} · {fmtDateTime(c.set_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="grid gap-6 border-t border-[#262626] pt-6 sm:grid-cols-2">
            {/* Halt Form */}
            <form
              action={haltAction}
              className="space-y-3 rounded-lg border border-red-950/40 bg-red-950/10 p-4"
            >
              <div className="text-xs font-semibold uppercase tracking-wider text-red-300">
                Trigger Halt
              </div>
              <select name="scope" className={inputCls} defaultValue="global">
                <option value="global">Global (All Outreach)</option>
                <option value="identity">Sending Identity</option>
                <option value="campaign">Specific Campaign</option>
              </select>
              <input
                name="scope_id"
                placeholder="Scope UUID (if identity/campaign)"
                className={`${inputCls} font-mono text-xs`}
              />
              <input
                name="reason"
                placeholder="Reason for halt"
                className={inputCls}
                required
              />
              <SubmitButton variant="danger" className="w-full">
                Activate Halt
              </SubmitButton>
            </form>

            {/* Resume Form */}
            <form
              action={resumeAction}
              className="space-y-3 rounded-lg border border-[#262626] bg-[#0f0f0f] p-4"
            >
              <div className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Resume Sending
              </div>
              <select name="scope" className={inputCls} defaultValue="global">
                <option value="global">Global (All Outreach)</option>
                <option value="identity">Sending Identity</option>
                <option value="campaign">Specific Campaign</option>
              </select>
              <input
                name="scope_id"
                placeholder="Scope UUID (if identity/campaign)"
                className={`${inputCls} font-mono text-xs`}
              />
              <input
                name="confirm"
                placeholder="Type RESUME to confirm"
                className={`${inputCls} font-mono uppercase`}
                required
              />
              <SubmitButton variant="primary" className="w-full">
                Resume Operations
              </SubmitButton>
            </form>
          </div>
        </Card>

        {/* Sending Identities */}
        <Card
          title={`Sending Identities (${data.identities.length})`}
          subtitle="Warmup & domain reputation"
        >
          {data.identities.length === 0 ? (
            <EmptyState
              title="No sending identities registered"
              hint="Run scripts/seed_dev.py to initialize default identity."
            />
          ) : (
            <ul className="space-y-3 divide-y divide-[#222222]">
              {data.identities.map((i) => (
                <li key={i.id} className="pt-3 first:pt-0">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white">
                      {i.display_name}
                    </span>
                    <Badge
                      tone={
                        i.health === "healthy"
                          ? "green"
                          : i.health === "halted"
                            ? "red"
                            : "amber"
                      }
                      dot
                    >
                      {i.health}
                    </Badge>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-xs text-zinc-400">
                    <span className="font-mono text-zinc-500">
                      {i.email ?? "redacted"}
                    </span>
                    <span>
                      Daily Cap:{" "}
                      {i.daily_cap_override
                        ? `${i.daily_cap_override}/day`
                        : "Adaptive"}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-8 lg:grid-cols-2">
        {/* Paused Threads */}
        <Card
          title={`Paused Inbound Threads (${data.paused.length})`}
          subtitle="Awaiting operator classification"
        >
          {data.paused.length === 0 ? (
            <EmptyState title="No threads awaiting human review" />
          ) : (
            <ul className="space-y-4">
              {data.paused.map((t) => (
                <li
                  key={t.id}
                  className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4 space-y-3"
                >
                  <div className="flex items-center justify-between text-xs">
                    <Badge tone="amber">Needs Review</Badge>
                    <span className="font-mono text-zinc-500">
                      {fmtDateTime(t.created_at)}
                    </span>
                  </div>
                  {t.latest_inbound ? (
                    <div className="text-xs text-zinc-300">
                      <span className="text-zinc-500">Classification:</span>{" "}
                      <strong className="text-white">
                        {t.latest_inbound.classification ?? "unclassified"}
                      </strong>{" "}
                      {t.latest_inbound.classification_confidence != null && (
                        <span className="text-zinc-500 font-mono">
                          (
                          {(
                            t.latest_inbound.classification_confidence * 100
                          ).toFixed(0)}
                          % conf.)
                        </span>
                      )}
                    </div>
                  ) : null}
                  <form
                    action={resolvePausedAction.bind(null, t.id)}
                    className="flex flex-wrap gap-2 pt-2 border-t border-[#222222]"
                  >
                    {t.outreach_id ? (
                      <>
                        <SubmitButton
                          name="action"
                          value="mark_replied"
                          variant="primary"
                          className="px-2.5 py-1 text-xs"
                        >
                          Confirm Reply
                        </SubmitButton>
                        <SubmitButton
                          name="action"
                          value="mark_unsubscribe"
                          variant="danger"
                          className="px-2.5 py-1 text-xs"
                        >
                          Confirm Unsubscribe
                        </SubmitButton>
                      </>
                    ) : null}
                    <SubmitButton
                      name="action"
                      value="ignore"
                      variant="ghost"
                      className="px-2.5 py-1 text-xs"
                    >
                      Ignore & Close
                    </SubmitButton>
                  </form>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* Dead-Letter Queue */}
        <Card
          title={`Dead-Letter Queue (${data.dlq.length} items)`}
          subtitle="Exhausted retry boundary"
        >
          {data.dlq.length === 0 ? (
            <EmptyState title="Dead-letter queue is clear" />
          ) : (
            <ul className="space-y-4">
              {data.dlq.map((item) => (
                <li
                  key={item.id}
                  className="rounded-lg border border-red-950/40 bg-red-950/10 p-4 space-y-2"
                >
                  <div className="flex items-center justify-between text-xs">
                    <Badge tone="red">{item.queue}</Badge>
                    <span className="font-mono text-zinc-500">
                      {item.attempts} retries ·{" "}
                      {fmtDateTime(item.first_failed_at)}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-red-200">
                    {item.error_class}
                  </p>
                  {item.redacted_detail ? (
                    <p className="text-[11px] font-mono text-zinc-400">
                      {item.redacted_detail}
                    </p>
                  ) : null}
                  <form
                    action={replayDlqAction.bind(null, item.id)}
                    className="pt-2"
                  >
                    <SubmitButton
                      variant="secondary"
                      className="px-3 py-1 text-xs"
                    >
                      Replay Job →
                    </SubmitButton>
                  </form>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

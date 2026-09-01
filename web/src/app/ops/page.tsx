import { SubmitButton } from "@/components/forms";
import {
  Badge,
  Card,
  Flash,
  inputCls,
  PageHeader,
  tableCls,
  tdCls,
  thCls,
  trCls,
} from "@/components/ui";
import {
  recoveryConfirmAction,
  recoveryReconcileAction,
  recoveryResumeAction,
  runRetentionAction,
} from "@/lib/actions";
import { apiGet } from "@/lib/api";
import { fmtDateTime, fmtDuration, fmtPct, fmtUsd, humanize } from "@/lib/format";
import type { OpsState } from "@/lib/types";

/** Format one flat metric value based on its key suffix. */
function fmtMetric(key: string, value: number): string {
  if (key.endsWith("_rate") || key.endsWith("_ratio")) return fmtPct(value);
  if (key.includes("usd")) return fmtUsd(value);
  if (key.endsWith("lag_seconds")) return fmtDuration(value);
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}

function MetricGrid({ prefix, metrics }: { prefix: string; metrics: Record<string, number> }) {
  const entries = Object.entries(metrics).filter(([k]) => k.startsWith(`${prefix}_`));
  if (entries.length === 0) return <p className="text-sm text-zinc-500">No data yet.</p>;
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt className="text-xs uppercase tracking-wide text-zinc-500">
            {humanize(key.slice(prefix.length + 1))}
          </dt>
          <dd className="text-lg font-semibold tabular-nums text-zinc-100">
            {fmtMetric(key, value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

interface QueueRow {
  queue: string;
  queued: number;
  leased: number;
  dead: number;
  lag_seconds: number;
}

function queueRows(metrics: Record<string, number>): QueueRow[] {
  const names = new Set<string>();
  for (const key of Object.keys(metrics)) {
    const match = /^queue_(.+)_(queued|leased|dead|lag_seconds)$/.exec(key);
    if (match) names.add(match[1]);
  }
  return [...names].map((queue) => ({
    queue,
    queued: metrics[`queue_${queue}_queued`] ?? 0,
    leased: metrics[`queue_${queue}_leased`] ?? 0,
    dead: metrics[`queue_${queue}_dead`] ?? 0,
    lag_seconds: metrics[`queue_${queue}_lag_seconds`] ?? 0,
  }));
}

export default async function OpsPage({
  searchParams,
}: {
  searchParams: Promise<{ ok?: string; error?: string }>;
}) {
  const params = await searchParams;
  const data = await apiGet<OpsState>("/api/v1/ops");
  const { metrics, alerts, recovery, checklist, missing, runs, retention, retention_policy } = data;

  return (
    <>
      <PageHeader
        title="Operations"
        description="Funnel, queues, delivery rates, LLM budget, alerts, recovery, and retention — the operator's single pane."
      />
      <Flash ok={params.ok} error={params.error} />

      {alerts.length > 0 ? (
        <Card title="Firing alerts" className="mb-6">
          <ul className="space-y-2">
            {alerts.map((a) => (
              // Alert names are not unique (one `queue_backlog` per lagging
              // queue, one `sending_halted` per halt) — key by name+detail.
              <li key={`${a.name}:${a.detail}`} className="flex items-start gap-3 text-sm">
                <Badge
                  tone={a.severity === "critical" ? "red" : a.severity === "warning" ? "amber" : "blue"}
                >
                  {a.severity}
                </Badge>
                <span>
                  <span className="font-medium text-zinc-200">{a.name}</span>
                  <span className="text-zinc-400"> — {a.detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Funnel">
          <MetricGrid prefix="funnel" metrics={metrics} />
        </Card>
        <Card title="Delivery">
          <MetricGrid prefix="delivery" metrics={metrics} />
        </Card>
        <Card title="LLM budget">
          <MetricGrid prefix="llm" metrics={metrics} />
        </Card>
        <Card title="Draft quality">
          <MetricGrid prefix="quality" metrics={metrics} />
        </Card>
        <Card title="Sheet sync">
          <MetricGrid prefix="sync" metrics={metrics} />
        </Card>

        <Card title="Queues">
          <table className={tableCls}>
            <thead>
              <tr>
                <th className={thCls}>Queue</th>
                <th className={thCls}>Queued</th>
                <th className={thCls}>Leased</th>
                <th className={thCls}>Dead</th>
                <th className={thCls}>Lag</th>
              </tr>
            </thead>
            <tbody>
              {queueRows(metrics).map((q) => (
                <tr key={q.queue} className={trCls}>
                  <td className={`${tdCls} font-medium text-zinc-200`}>{q.queue}</td>
                  <td className={`${tdCls} tabular-nums`}>{q.queued}</td>
                  <td className={`${tdCls} tabular-nums`}>{q.leased}</td>
                  <td className={`${tdCls} tabular-nums ${q.dead ? "text-red-300" : ""}`}>
                    {q.dead}
                  </td>
                  <td className={`${tdCls} tabular-nums`}>{fmtDuration(q.lag_seconds)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Recovery (restore checklist)">
          {recovery ? (
            <div className="space-y-4">
              <div className="flex items-center gap-2 text-sm">
                <Badge tone={recovery.state === "pending" ? "amber" : "blue"}>{recovery.state}</Badge>
                <span className="text-zinc-400">
                  {recovery.source_archive || "unknown archive"} · started{" "}
                  {fmtDateTime(recovery.started_at)} by {recovery.started_by}
                </span>
              </div>
              <ol className="space-y-1.5">
                {checklist.map((item) => (
                  <li key={item.step} className="flex items-center gap-2 text-sm">
                    <span
                      aria-hidden
                      className={`flex h-4 w-4 items-center justify-center rounded-full text-[10px] ${
                        item.done ? "bg-emerald-500/20 text-emerald-300" : "bg-zinc-800 text-zinc-500"
                      }`}
                    >
                      {item.done ? "✓" : "·"}
                    </span>
                    <span className={item.done ? "text-zinc-300" : "text-zinc-500"}>
                      {humanize(item.step)}
                    </span>
                    {item.done && item.at ? (
                      <span className="text-xs text-zinc-600">{fmtDateTime(item.at)}</span>
                    ) : null}
                  </li>
                ))}
              </ol>
              <div className="space-y-2 border-t border-zinc-800 pt-3">
                {recovery.state === "pending" && missing.length > 0 ? (
                  <form action={recoveryReconcileAction.bind(null, recovery.id)}>
                    <SubmitButton variant="ghost">Run reconciliation</SubmitButton>
                  </form>
                ) : null}
                {recovery.state === "reconciled" || (recovery.state === "pending" && missing.length === 0) ? (
                  <>
                    <form
                      action={recoveryConfirmAction.bind(null, recovery.id)}
                      className="flex flex-wrap items-center gap-2"
                    >
                      <input name="confirm" placeholder="type CONFIRM" className={`${inputCls} w-36`} />
                      <input name="notes" placeholder="notes (optional)" className={`${inputCls} flex-1`} />
                      <SubmitButton variant="warn">Confirm</SubmitButton>
                    </form>
                    <form
                      action={recoveryResumeAction.bind(null, recovery.id)}
                      className="flex flex-wrap items-center gap-2"
                    >
                      <input name="confirm" placeholder="type RESUME" className={`${inputCls} w-36`} />
                      <SubmitButton variant="primary">Clear restore halt</SubmitButton>
                    </form>
                  </>
                ) : null}
              </div>
            </div>
          ) : (
            <p className="text-sm text-zinc-500">
              No open recovery run. A DB restore opens one automatically (halt → reconcile →
              confirm → resume).
            </p>
          )}
          {runs.length > 0 ? (
            <div className="mt-4 border-t border-zinc-800 pt-3">
              <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                Recent runs
              </div>
              <ul className="space-y-1 text-sm text-zinc-400">
                {runs.map((run) => (
                  <li key={run.id} className="flex items-center gap-2">
                    <Badge tone={run.state === "resumed" ? "green" : "zinc"}>{run.state}</Badge>
                    <span className="truncate">{run.source_archive || "—"}</span>
                    <span className="text-xs text-zinc-600">{fmtDateTime(run.started_at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </Card>

        <Card title="Retention">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Contacts due</dt>
              <dd className="text-lg font-semibold tabular-nums text-zinc-100">
                {retention.contacts_due}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Inbound due</dt>
              <dd className="text-lg font-semibold tabular-nums text-zinc-100">
                {retention.inbound_due}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Import rows due</dt>
              <dd className="text-lg font-semibold tabular-nums text-zinc-100">
                {retention.import_rows_due}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-zinc-500">Suppressions kept</dt>
              <dd className="text-lg font-semibold tabular-nums text-zinc-100">
                {retention.suppressions_active}
              </dd>
            </div>
          </dl>
          <p className="mt-3 text-xs text-zinc-500">
            Policy: contacts purge after {retention_policy.contact_days}d without engagement ·
            inbound payloads redact after {retention_policy.inbound_days}d. Suppression hashes are
            never deleted.
          </p>
          <form action={runRetentionAction} className="mt-4">
            <SubmitButton variant="ghost">Run retention pass now</SubmitButton>
          </form>
        </Card>
      </div>
    </>
  );
}

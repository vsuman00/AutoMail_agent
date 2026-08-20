import { Badge, Card, PageHeader, Stat } from "@/components/ui";
import { apiGet } from "@/lib/api";
import type { Alert, DashboardStats } from "@/lib/types";

interface AlertFeed {
  count: number;
  critical: number;
  alerts: Alert[];
}

export default async function DashboardPage() {
  const stats = await apiGet<DashboardStats>("/api/v1/dashboard");
  let feed: AlertFeed | null = null;
  try {
    feed = await apiGet<AlertFeed>("/api/alerts");
  } catch {
    feed = null; // alerts are advisory — never block the dashboard
  }
  const firing = feed?.alerts ?? [];

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Platform state at a glance. Every send is policy-gated; anything that needs a human surfaces here."
      />

      {firing.length > 0 ? (
        <Card
          title={
            <span className="flex items-center gap-2">
              Firing alerts
              {feed && feed.critical > 0 ? <Badge tone="red">{feed.critical} critical</Badge> : null}
            </span>
          }
          className="mb-6"
        >
          <ul className="space-y-2">
            {firing.map((alert) => (
              // Alert names are not unique — the API emits one `queue_backlog`
              // per lagging queue and one `sending_halted` per halt. `detail`
              // carries the queue/scope, so name+detail identifies an instance.
              <li key={`${alert.name}:${alert.detail}`} className="flex items-start gap-3 text-sm">
                <Badge
                  tone={
                    alert.severity === "critical"
                      ? "red"
                      : alert.severity === "warning"
                        ? "amber"
                        : "blue"
                  }
                >
                  {alert.severity}
                </Badge>
                <div>
                  <span className="font-medium text-zinc-200">{alert.name}</span>
                  <span className="text-zinc-400"> — {alert.detail}</span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        <Stat label="Contacts" value={stats.contacts} href="/import" />
        <Stat label="Campaigns" value={stats.campaigns} href="/campaigns" />
        <Stat
          label="Drafts to review"
          value={stats.drafts_pending}
          href="/drafts"
          tone={stats.drafts_pending > 0 ? "amber" : "zinc"}
        />
        <Stat label="Delivery events" value={stats.sends} />
        <Stat label="Suppressions" value={stats.suppressions} />
        <Stat
          label="Active halts"
          value={stats.halts}
          href="/controls"
          tone={stats.halts > 0 ? "red" : "green"}
        />
        <Stat
          label="DLQ open"
          value={stats.dlq_open}
          href="/controls"
          tone={stats.dlq_open > 0 ? "red" : "green"}
        />
      </div>

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <Card title="Workflow">
          <ol className="list-decimal space-y-2 pl-5 text-sm text-zinc-400">
            <li>Import a contact sheet (CSV/XLSX) — rows are validated, deduped, quarantined on error.</li>
            <li>Confirm your claims — drafting agents may only use verified facts.</li>
            <li>Create a campaign from an active, lint-passed template version.</li>
            <li>Validate eligibility, approve, start — then review every draft.</li>
            <li>Enqueue approved outreach; workers handle the send window.</li>
          </ol>
        </Card>
        <Card title="Safety invariant">
          <p className="text-sm leading-relaxed text-zinc-400">
            No email is sent unless it is eligible, policy-approved, linked to an
            immutable approved draft, within rate limits, not suppressed, and the
            safety controls are clear. Halts are enforced in the send gate —
            alerts above are advisory signals for the operator.
          </p>
        </Card>
      </div>
    </>
  );
}

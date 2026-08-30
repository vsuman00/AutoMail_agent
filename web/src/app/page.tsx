import Link from "next/link";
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
    <div className="space-y-8">
      <PageHeader
        title="Outreach Overview"
        description="High-precision recruiter outreach platform. Every message is grounded, verified against factual claims, and strictly policy-gated."
      >
        <Link
          href="/import"
          className="inline-flex items-center justify-center rounded-lg border border-[#333333] bg-[#1a1a1a] px-3.5 py-2 text-xs font-semibold text-zinc-200 transition-all hover:bg-[#262626] active:scale-[0.98]"
        >
          + Import Contacts
        </Link>
        <Link
          href="/campaigns"
          className="inline-flex items-center justify-center rounded-lg border border-[#333333] bg-[#1a1a1a] px-3.5 py-2 text-xs font-semibold text-zinc-200 transition-all hover:bg-[#262626] active:scale-[0.98]"
        >
          + New Campaign
        </Link>
        {stats.drafts_pending > 0 && (
          <Link
            href="/drafts"
            className="inline-flex items-center justify-center rounded-lg bg-[#faff69] px-4 py-2 text-xs font-bold text-black transition-all hover:bg-[#e6eb52] active:scale-[0.98] shadow-sm"
          >
            Review {stats.drafts_pending} Drafts →
          </Link>
        )}
      </PageHeader>

      {/* Critical Alert Banner */}
      {firing.length > 0 ? (
        <Card
          title={
            <div className="flex items-center gap-2">
              <span>Operational Signals</span>
              {feed && feed.critical > 0 ? (
                <Badge tone="red" dot>{feed.critical} Critical</Badge>
              ) : null}
            </div>
          }
          className="border-amber-800/40 bg-amber-950/10"
        >
          <ul className="space-y-2.5">
            {firing.map((alert) => (
              <li
                key={`${alert.name}:${alert.detail}`}
                className="flex items-center gap-3 text-sm"
              >
                <Badge
                  tone={
                    alert.severity === "critical"
                      ? "red"
                      : alert.severity === "warning"
                        ? "amber"
                        : "blue"
                  }
                  dot
                >
                  {alert.severity}
                </Badge>
                <div>
                  <span className="font-semibold text-white">{alert.name}</span>
                  <span className="text-zinc-400"> — {alert.detail}</span>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      {/* Primary Key Metrics */}
      <div>
        <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-zinc-400">
          Core Metrics
        </div>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          <Stat
            label="Contacts Intake"
            value={stats.contacts}
            href="/import"
            hint="Total deduplicated contacts"
          />
          <Stat
            label="Active Campaigns"
            value={stats.campaigns}
            href="/campaigns"
            hint="Batch outreach pipelines"
          />
          <Stat
            label="Pending Reviews"
            value={stats.drafts_pending}
            href="/drafts"
            tone={stats.drafts_pending > 0 ? "yellow" : "zinc"}
            hint="Requires operator approval"
          />
          <Stat
            label="Verified Sends"
            value={stats.sends}
            tone="green"
            hint="Accepted delivery events"
          />
          <Stat
            label="Active Suppressions"
            value={stats.suppressions}
            hint="Global opt-out / DNC list"
          />
          <Stat
            label="Safety Halts"
            value={stats.halts}
            href="/controls"
            tone={stats.halts > 0 ? "red" : "zinc"}
            hint="Automatic circuit breakers"
          />
          <Stat
            label="Dead-Letter Queue"
            value={stats.dlq_open}
            href="/controls"
            tone={stats.dlq_open > 0 ? "red" : "zinc"}
            hint="Unrecoverable job failures"
          />
        </div>
      </div>

      {/* Guided 5-Step Pipeline Overview */}
      <Card title="Grounded Outreach Pipeline" subtitle="Strict policy gates at every stage">
        <div className="grid gap-4 md:grid-cols-5">
          <div className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#262626] text-xs font-bold text-zinc-300">
              1
            </div>
            <div className="mt-3 text-sm font-semibold text-white">Intake & Dedup</div>
            <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
              Upload CSV/Sheets. Automatic email hashing, MX verification, and suppression checks.
            </p>
          </div>

          <div className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#262626] text-xs font-bold text-zinc-300">
              2
            </div>
            <div className="mt-3 text-sm font-semibold text-white">Claim Verification</div>
            <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
              Define candidate achievements and proof. Agents are restricted to verified claims only.
            </p>
          </div>

          <div className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#262626] text-xs font-bold text-zinc-300">
              3
            </div>
            <div className="mt-3 text-sm font-semibold text-white">Sealed Batching</div>
            <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
              Campaigns bind to immutable contact sets. Rate limits and sending identities enforced.
            </p>
          </div>

          <div className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#262626] text-xs font-bold text-zinc-300">
              4
            </div>
            <div className="mt-3 text-sm font-semibold text-white">Draft QA & Review</div>
            <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
              Deterministic sentence ledger audit. Human operator approves or rejects every message.
            </p>
          </div>

          <div className="rounded-lg border border-[#262626] bg-[#0d0d0d] p-4">
            <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#faff69] text-xs font-bold text-black">
              5
            </div>
            <div className="mt-3 text-sm font-semibold text-white">Pre-Send Gate</div>
            <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
              Atomic re-verification of evidence freshness, envelope hash, and recipient state before send.
            </p>
          </div>
        </div>
      </Card>
    </div>
  );
}

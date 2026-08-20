/** Shared UI primitives (server-component safe) + the tone system for states. */

import Link from "next/link";
import type { ReactNode } from "react";

export type Tone = "zinc" | "green" | "red" | "amber" | "blue" | "violet";

const TONE_CLASSES: Record<Tone, string> = {
  zinc: "bg-zinc-700/50 text-zinc-300 ring-zinc-600/50",
  green: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/40",
  red: "bg-red-500/15 text-red-300 ring-red-500/40",
  amber: "bg-amber-500/15 text-amber-300 ring-amber-500/40",
  blue: "bg-sky-500/15 text-sky-300 ring-sky-500/40",
  violet: "bg-violet-500/15 text-violet-300 ring-violet-500/40",
};

export function Badge({ tone = "zinc", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

/** Map domain states (outreach, campaign, QA, eligibility…) onto badge tones. */
export function stateTone(state: string | null | undefined): Tone {
  switch ((state ?? "").toUpperCase()) {
    case "READY_FOR_REVIEW":
    case "PENDING":
      return "amber";
    case "APPROVED":
    case "ELIGIBLE":
    case "PASSED":
    case "ACTIVE":
    case "HEALTHY":
    case "SENT":
    case "REPLIED":
    case "OK":
    case "VALID":
      return "green";
    case "REJECTED":
    case "BOUNCED":
    case "DO_NOT_CONTACT":
    case "HALTED":
    case "AUTH_FAILED":
    case "FAILED":
    case "REVOKED":
      return "red";
    case "RUNNING":
    case "QUEUED":
    case "SCHEDULED":
    case "DRAFTING":
    case "SYNCING":
      return "blue";
    case "WARNED":
    case "RATE_LIMITED":
    case "PAUSED_REVIEW":
    case "EXPIRED":
    case "CONFLICT":
      return "amber";
    default:
      return "zinc";
  }
}

export function StateBadge({ state }: { state: string | null | undefined }) {
  return <Badge tone={stateTone(state)}>{state ?? "—"}</Badge>;
}

export function PageHeader({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-50">{title}</h1>
        {description ? <p className="mt-1 max-w-2xl text-sm text-zinc-400">{description}</p> : null}
      </div>
      {children ? <div className="flex items-center gap-2">{children}</div> : null}
    </div>
  );
}

export function Card({
  title,
  children,
  className = "",
}: {
  title?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-zinc-800 bg-zinc-900/60 p-5 shadow-sm shadow-black/20 ${className}`}
    >
      {title ? (
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-zinc-400">
          {title}
        </h2>
      ) : null}
      {children}
    </section>
  );
}

export function Stat({
  label,
  value,
  href,
  tone = "zinc",
}: {
  label: string;
  value: ReactNode;
  href?: string;
  tone?: Tone;
}) {
  const accent =
    tone === "red"
      ? "text-red-400"
      : tone === "amber"
        ? "text-amber-300"
        : tone === "green"
          ? "text-emerald-300"
          : "text-zinc-50";
  const body = (
    <>
      <div className={`text-3xl font-semibold tabular-nums ${accent}`}>{value}</div>
      <div className="mt-1 text-xs font-medium uppercase tracking-wide text-zinc-500">{label}</div>
    </>
  );
  const cls = `block rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 transition ${
    href ? "hover:border-zinc-600 hover:bg-zinc-900" : ""
  }`;
  return href ? (
    <Link href={href} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

export const thCls =
  "px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-zinc-500";
export const tdCls = "px-3 py-2.5 text-sm text-zinc-300 align-top";
export const trCls = "border-t border-zinc-800/80 hover:bg-zinc-900/80";
export const tableCls = "w-full border-collapse";

export const inputCls =
  "w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-200 placeholder-zinc-600 outline-none focus:border-emerald-500/60 focus:ring-2 focus:ring-emerald-500/20";

export const labelCls = "mb-1 block text-xs font-medium uppercase tracking-wide text-zinc-500";

export type BtnVariant = "primary" | "danger" | "ghost" | "warn";

export const btnCls: Record<BtnVariant, string> = {
  primary:
    "rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50",
  danger:
    "rounded-lg bg-red-600/90 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-50",
  warn: "rounded-lg bg-amber-600/90 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-amber-500 disabled:cursor-not-allowed disabled:opacity-50",
  ghost:
    "rounded-lg border border-zinc-700 px-3.5 py-2 text-sm font-semibold text-zinc-300 transition hover:border-zinc-500 hover:text-zinc-100 disabled:cursor-not-allowed disabled:opacity-50",
};

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-dashed border-zinc-800 p-8 text-center">
      <p className="text-sm font-medium text-zinc-400">{title}</p>
      {hint ? <p className="mt-1 text-xs text-zinc-600">{hint}</p> : null}
    </div>
  );
}

/** ok= / error= flash banners driven by server-action redirects. */
export function Flash({ ok, error }: { ok?: string; error?: string }) {
  if (!ok && !error) return null;
  return (
    <div
      className={`mb-4 rounded-lg border px-4 py-3 text-sm ${
        error
          ? "border-red-500/40 bg-red-500/10 text-red-300"
          : "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
      }`}
    >
      {error ?? ok}
    </div>
  );
}


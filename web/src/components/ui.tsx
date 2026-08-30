/** Shared UI primitives adhering to ClickHouse & Apple Precision Design System. */

import Link from "next/link";
import type { ReactNode } from "react";

export type Tone = "zinc" | "green" | "red" | "amber" | "blue" | "violet" | "yellow";

const TONE_CLASSES: Record<Tone, string> = {
  zinc: "bg-zinc-800/70 text-zinc-300 border-zinc-700/60",
  green: "bg-emerald-950/40 text-emerald-300 border-emerald-800/50",
  red: "bg-red-950/40 text-red-300 border-red-800/50",
  amber: "bg-amber-950/40 text-amber-300 border-amber-800/50",
  blue: "bg-blue-950/40 text-blue-300 border-blue-800/50",
  violet: "bg-purple-950/40 text-purple-300 border-purple-800/50",
  yellow: "bg-[#faff69]/10 text-[#faff69] border-[#faff69]/30",
};

export function Badge({
  tone = "zinc",
  dot = false,
  children,
}: {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
}) {
  const dotColor: Record<Tone, string> = {
    zinc: "bg-zinc-400",
    green: "bg-emerald-400",
    red: "bg-red-400",
    amber: "bg-amber-400",
    blue: "bg-blue-400",
    violet: "bg-purple-400",
    yellow: "bg-[#faff69]",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tracking-wide transition-colors ${TONE_CLASSES[tone]}`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${dotColor[tone]}`} />}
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
  return (
    <Badge tone={stateTone(state)} dot>
      {state ?? "—"}
    </Badge>
  );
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
    <div className="mb-8 flex flex-col justify-between gap-4 border-b border-[#262626] pb-6 sm:flex-row sm:items-end">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">{title}</h1>
        {description ? (
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-zinc-400">{description}</p>
        ) : null}
      </div>
      {children ? <div className="flex flex-wrap items-center gap-2.5">{children}</div> : null}
    </div>
  );
}

export function Card({
  title,
  subtitle,
  children,
  className = "",
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-[#262626] bg-[#141414] p-6 shadow-sm transition-all hover:border-[#333333] ${className}`}
    >
      {title ? (
        <div className="mb-5 border-b border-[#262626]/80 pb-3">
          <h2 className="text-sm font-semibold tracking-wide text-zinc-200">{title}</h2>
          {subtitle ? <p className="mt-0.5 text-xs text-zinc-400">{subtitle}</p> : null}
        </div>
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
  hint,
}: {
  label: string;
  value: ReactNode;
  href?: string;
  tone?: Tone;
  hint?: string;
}) {
  const accent =
    tone === "red"
      ? "text-red-400"
      : tone === "amber"
        ? "text-amber-400"
        : tone === "green"
          ? "text-emerald-400"
          : tone === "yellow"
            ? "text-[#faff69]"
            : "text-white";

  const body = (
    <>
      <div className="flex items-baseline justify-between gap-2">
        <div className={`text-3xl font-bold tracking-tight tabular-nums sm:text-4xl ${accent}`}>
          {value}
        </div>
        {href && (
          <span className="text-xs font-semibold text-zinc-500 transition-transform group-hover:translate-x-0.5 group-hover:text-zinc-300">
            →
          </span>
        )}
      </div>
      <div className="mt-2 text-xs font-medium tracking-wide text-zinc-400">{label}</div>
      {hint && <div className="mt-1 text-[11px] text-zinc-500">{hint}</div>}
    </>
  );

  const cls = `group block rounded-xl border border-[#262626] bg-[#141414] p-5 transition-all hover:border-[#383838] hover:bg-[#1a1a1a] ${
    href ? "cursor-pointer" : ""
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
  "px-4 py-3 text-left text-xs font-semibold tracking-wider text-zinc-400 uppercase border-b border-[#262626] bg-[#111111]";
export const tdCls = "px-4 py-3 text-sm text-zinc-300 align-middle border-b border-[#222222]";
export const trCls = "transition-colors hover:bg-[#191919] group";
export const tableCls = "w-full border-collapse text-left";

export const inputCls =
  "w-full rounded-lg border border-[#2a2a2a] bg-[#0f0f0f] px-3.5 py-2 text-sm text-white placeholder-zinc-500 outline-none transition-all focus:border-[#faff69] focus:ring-1 focus:ring-[#faff69]/40 disabled:opacity-50 disabled:cursor-not-allowed";

export const labelCls = "mb-1.5 block text-xs font-semibold tracking-wide text-zinc-300";

export type BtnVariant = "primary" | "danger" | "ghost" | "warn" | "secondary";

export const btnCls: Record<BtnVariant, string> = {
  primary:
    "inline-flex items-center justify-center rounded-lg bg-[#faff69] px-4 py-2 text-sm font-semibold text-black transition-all hover:bg-[#e6eb52] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 shadow-sm",
  secondary:
    "inline-flex items-center justify-center rounded-lg border border-[#333333] bg-[#1a1a1a] px-4 py-2 text-sm font-semibold text-zinc-200 transition-all hover:bg-[#262626] hover:border-zinc-500 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50",
  ghost:
    "inline-flex items-center justify-center rounded-lg border border-[#2a2a2a] bg-transparent px-3.5 py-2 text-sm font-medium text-zinc-300 transition-all hover:bg-[#1a1a1a] hover:text-white active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50",
  danger:
    "inline-flex items-center justify-center rounded-lg bg-red-600/90 px-4 py-2 text-sm font-semibold text-white transition-all hover:bg-red-500 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 shadow-sm",
  warn:
    "inline-flex items-center justify-center rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white transition-all hover:bg-amber-500 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 shadow-sm",
};

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#2a2a2a] bg-[#111111]/40 p-10 text-center">
      <div className="flex h-10 w-10 items-center justify-center rounded-full border border-[#2a2a2a] bg-[#1a1a1a] text-zinc-400">
        ✦
      </div>
      <h3 className="mt-3 text-sm font-semibold text-zinc-200">{title}</h3>
      {hint ? <p className="mt-1 max-w-sm text-xs leading-relaxed text-zinc-400">{hint}</p> : null}
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

/** ok= / error= flash banners driven by server-action redirects. */
export function Flash({ ok, error }: { ok?: string; error?: string }) {
  if (!ok && !error) return null;
  return (
    <div
      className={`mb-6 flex items-center gap-3 rounded-lg border px-4 py-3 text-sm font-medium animate-in fade-in duration-200 ${
        error
          ? "border-red-800/60 bg-red-950/40 text-red-200"
          : "border-emerald-800/60 bg-emerald-950/40 text-emerald-200"
      }`}
    >
      <span className="text-base">{error ? "⚠" : "✓"}</span>
      <span>{error ?? ok}</span>
    </div>
  );
}

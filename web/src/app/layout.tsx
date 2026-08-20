import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { SideNav } from "@/components/nav";
import { Badge } from "@/components/ui";
import { apiGet } from "@/lib/api";
import type { Health } from "@/lib/types";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "AutoMail · Control Plane",
  description: "Policy-controlled recruiter outreach platform",
};

export const dynamic = "force-dynamic";

async function BackendBadge() {
  let health: Health | null = null;
  try {
    health = await apiGet<Health>("/api/healthz");
  } catch {
    health = null;
  }
  if (!health) {
    return <Badge tone="red">API offline — run `make dev`</Badge>;
  }
  return (
    <div className="flex items-center gap-2 text-xs text-zinc-500">
      <Badge tone={health.env === "prod" ? "red" : health.env === "staging" ? "amber" : "green"}>
        {health.env}
      </Badge>
      <Badge tone={health.llm_mode === "off" ? "zinc" : "violet"}>llm: {health.llm_mode}</Badge>
      <span className="hidden sm:inline">v{health.version}</span>
    </div>
  );
}

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      // Browser extensions (e.g. LanguageTool adds `data-lt-installed`) mutate
      // <html> before hydration — ignore attribute mismatches on this element.
      suppressHydrationWarning
    >
      <body className="min-h-full font-sans">
        <div className="flex min-h-screen">
          <aside className="flex w-56 shrink-0 flex-col border-r border-zinc-800 bg-zinc-950">
            <div className="flex items-center gap-2 border-b border-zinc-800 px-5 py-4">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/15 text-sm font-bold text-emerald-300 ring-1 ring-inset ring-emerald-500/40">
                A
              </span>
              <div>
                <div className="text-sm font-semibold tracking-tight text-zinc-50">AutoMail</div>
                <div className="text-[10px] uppercase tracking-widest text-zinc-600">
                  control plane
                </div>
              </div>
            </div>
            <SideNav />
            <div className="border-t border-zinc-800 px-5 py-3 text-[11px] leading-relaxed text-zinc-600">
              No email is sent unless it is eligible, policy-approved, within
              limits, and unsuppressed.
            </div>
          </aside>
          <div className="flex min-w-0 flex-1 flex-col">
            <header className="flex items-center justify-end gap-3 border-b border-zinc-800 px-6 py-3">
              <BackendBadge />
            </header>
            <main className="w-full max-w-6xl flex-1 p-6">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}

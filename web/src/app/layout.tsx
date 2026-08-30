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
  description: "High-precision grounded recruiter outreach platform",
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
    return <Badge tone="red" dot>API Offline</Badge>;
  }
  return (
    <div className="flex items-center gap-3 text-xs text-zinc-400">
      <Badge
        tone={health.env === "prod" ? "red" : health.env === "staging" ? "amber" : "green"}
        dot
      >
        {health.env}
      </Badge>
      <Badge tone={health.llm_mode === "off" ? "zinc" : "violet"}>
        LLM: {health.llm_mode}
      </Badge>
      <span className="hidden font-mono text-[11px] text-zinc-500 sm:inline">
        v{health.version}
      </span>
    </div>
  );
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
      suppressHydrationWarning
    >
      <body className="min-h-full bg-[#0a0a0a] font-sans text-zinc-100 selection:bg-[#faff69] selection:text-black">
        <div className="flex min-h-screen">
          {/* Sidebar */}
          <aside className="flex w-64 shrink-0 flex-col border-r border-[#262626] bg-[#0d0d0d]">
            {/* App Brand Header */}
            <div className="flex items-center gap-3 border-b border-[#262626] px-5 py-4">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#faff69] text-sm font-black text-black shadow-sm">
                ⚡
              </span>
              <div>
                <div className="text-sm font-bold tracking-tight text-white">AutoMail</div>
                <div className="text-[10px] font-semibold uppercase tracking-widest text-zinc-500">
                  Control Plane
                </div>
              </div>
            </div>

            <SideNav />

            {/* Invariant Footer */}
            <div className="border-t border-[#262626] p-4 text-[11px] leading-relaxed text-zinc-500">
              <span className="font-semibold text-zinc-400">Policy Invariant:</span> Every send is strictly grounded, verified, and unsuppressed.
            </div>
          </aside>

          {/* Main Content Area */}
          <div className="flex min-w-0 flex-1 flex-col">
            <header className="flex h-14 items-center justify-between border-b border-[#262626] bg-[#0a0a0a]/80 px-8 backdrop-blur-md sticky top-0 z-10">
              <div className="flex items-center gap-2 text-xs text-zinc-400">
                <span className="text-zinc-500">Workspace:</span>
                <span className="font-medium text-zinc-200">Default Workspace</span>
              </div>
              <BackendBadge />
            </header>
            <main className="w-full max-w-7xl flex-1 px-8 py-8">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}

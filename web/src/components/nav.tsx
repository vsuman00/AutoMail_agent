"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

interface NavItem {
  href: string;
  label: string;
  exact?: boolean;
  badge?: string;
  icon: string;
}

interface NavSection {
  title: string;
  items: NavItem[];
}

const SECTIONS: ReadonlyArray<NavSection> = [
  {
    title: "Outreach",
    items: [
      { href: "/", label: "Dashboard", exact: true, icon: "❖" },
      { href: "/drafts", label: "Review Queue", icon: "✎" },
      { href: "/campaigns", label: "Campaigns", icon: "⚑" },
    ],
  },
  {
    title: "Data & Grounding",
    items: [
      { href: "/import", label: "Contacts & Import", icon: "⇪" },
      { href: "/claims", label: "Verified Claims", icon: "✓" },
      { href: "/sync", label: "Sheets Sync", icon: "↻" },
    ],
  },
  {
    title: "System & Governance",
    items: [
      { href: "/settings", label: "Settings", icon: "⚙" },
      { href: "/ops", label: "Operations & DLQ", icon: "⚡" },
      { href: "/controls", label: "Safety Controls", icon: "⛨" },
    ],
  },
];

export function SideNav() {
  const pathname = usePathname();

  return (
    <nav className="flex-1 space-y-6 px-3 py-5">
      {SECTIONS.map((section) => (
        <div key={section.title}>
          <div className="px-3 mb-2 text-[11px] font-semibold tracking-wider text-zinc-500 uppercase">
            {section.title}
          </div>
          <div className="space-y-0.5">
            {section.items.map((item) => {
              const active = item.exact
                ? pathname === item.href
                : pathname === item.href ||
                  pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`group flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-all ${
                    active
                      ? "bg-[#1f1f1f] text-white shadow-sm border border-[#333333]"
                      : "text-zinc-400 hover:bg-[#161616] hover:text-zinc-200"
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <span
                      className={`text-xs font-semibold ${
                        active
                          ? "text-[#faff69]"
                          : "text-zinc-500 group-hover:text-zinc-300"
                      }`}
                    >
                      {item.icon}
                    </span>
                    <span>{item.label}</span>
                  </div>
                  {active && (
                    <span className="h-1.5 w-1.5 rounded-full bg-[#faff69]" />
                  )}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

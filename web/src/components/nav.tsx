"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS: ReadonlyArray<{ href: string; label: string; exact?: boolean }> = [
  { href: "/", label: "Dashboard", exact: true },
  { href: "/import", label: "Import" },
  { href: "/campaigns", label: "Campaigns" },
  { href: "/drafts", label: "Review" },
  { href: "/claims", label: "Claims" },
  { href: "/sync", label: "Sync" },
  { href: "/settings", label: "Settings" },
  { href: "/ops", label: "Ops" },
  { href: "/controls", label: "Controls" },
];

export function SideNav() {
  const pathname = usePathname();
  return (
    <nav className="flex-1 space-y-1 px-3 py-4">
      {ITEMS.map((item) => {
        const active = item.exact
          ? pathname === item.href
          : pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
              active
                ? "bg-emerald-500/10 text-emerald-300 ring-1 ring-inset ring-emerald-500/30"
                : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            }`}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

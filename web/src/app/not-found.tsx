import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl rounded-xl border border-zinc-800 bg-zinc-900/60 p-8 text-center">
      <h2 className="text-lg font-semibold text-zinc-100">Not found</h2>
      <p className="mt-2 text-sm text-zinc-400">
        That page — or the record it points at — doesn&apos;t exist.
      </p>
      <Link
        href="/"
        className="mt-4 inline-block rounded-lg border border-zinc-700 px-3.5 py-2 text-sm font-semibold text-zinc-300 transition hover:border-zinc-500 hover:text-zinc-100"
      >
        Back to dashboard
      </Link>
    </div>
  );
}

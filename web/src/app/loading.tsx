export default function Loading() {
  return (
    <div className="flex items-center gap-3 text-sm text-zinc-500">
      <span
        aria-hidden
        className="h-4 w-4 animate-spin rounded-full border-2 border-zinc-700 border-t-emerald-400"
      />
      Loading…
    </div>
  );
}

"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="mx-auto max-w-xl rounded-xl border border-red-500/40 bg-red-500/10 p-6">
      <h2 className="text-lg font-semibold text-red-200">Something failed</h2>
      <p className="mt-2 whitespace-pre-wrap text-sm text-red-300">{error.message}</p>
      <button
        onClick={reset}
        className="mt-4 rounded-lg bg-red-600/90 px-3.5 py-2 text-sm font-semibold text-white transition hover:bg-red-500"
      >
        Try again
      </button>
    </div>
  );
}

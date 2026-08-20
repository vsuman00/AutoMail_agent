"use client";

import { useFormStatus } from "react-dom";

import { btnCls, type BtnVariant } from "@/components/ui";

/** Submit button that disables itself and shows a spinner while the server
 * action runs (progressive enhancement — the plain form works without JS). */
export function SubmitButton({
  children,
  variant = "primary",
  name,
  value,
  className = "",
}: {
  children: React.ReactNode;
  variant?: BtnVariant;
  name?: string;
  value?: string;
  className?: string;
}) {
  const { pending } = useFormStatus();
  return (
    <button
      type="submit"
      name={name}
      value={value}
      disabled={pending}
      className={`${btnCls[variant]} inline-flex items-center justify-center gap-2 ${className}`}
    >
      {pending ? (
        <span
          aria-hidden
          className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-white/30 border-t-white"
        />
      ) : null}
      {children}
    </button>
  );
}

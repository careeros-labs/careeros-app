import type { ReactNode } from "react";

export function Chip({
  selected,
  kind = "filter",
  onClick,
  children,
  large = false,
  describedBy,
}: {
  selected: boolean;
  /** "filter": pressing a selected chip removes it (shows ×). "choice": pick one of several, nothing to remove. */
  kind?: "filter" | "choice";
  onClick: () => void;
  children: ReactNode;
  /** 44 px tall, for places a thumb taps often (Money). */
  large?: boolean;
  describedBy?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-describedby={describedBy}
      onClick={onClick}
      className={`inline-flex ${large ? "min-h-11 whitespace-nowrap" : "min-h-11 md:min-h-6"} items-center gap-1.5 rounded-full border px-3 font-medium md:px-2.5 ${
        selected ? "btn-main" : "border-line-strong text-ink hover:bg-soft"
      }`}
    >
      {children}
      {selected && kind === "filter" && <span aria-hidden="true">×</span>}
    </button>
  );
}

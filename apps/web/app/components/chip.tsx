import type { ReactNode } from "react";

export function Chip({
  selected,
  onClick,
  children,
  large = false,
}: {
  selected: boolean;
  onClick: () => void;
  children: ReactNode;
  /** 44 px tall, for places a thumb taps often (Money). */
  large?: boolean;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`inline-flex ${large ? "min-h-11" : "min-h-8"} items-center gap-1.5 rounded-full border px-3 font-medium ${
        selected ? "btn-main" : "border-line-strong text-ink hover:bg-soft"
      }`}
    >
      {children}
      {selected && <span aria-hidden="true">×</span>}
    </button>
  );
}

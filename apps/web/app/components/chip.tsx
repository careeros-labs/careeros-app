import type { ReactNode } from "react";

export function Chip({
  selected,
  onClick,
  children,
}: {
  selected: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 font-medium ${
        selected
          ? "border-primary bg-primary text-primary-ink"
          : "border-line-strong text-ink hover:bg-soft"
      }`}
    >
      {children}
      {selected && <span aria-hidden="true">×</span>}
    </button>
  );
}

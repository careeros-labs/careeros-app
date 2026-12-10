import { Link } from "react-router";

export type Clock = {
  name: string;
  daysLeft?: number;
  totalDays?: number;
  href: string;
  missing?: string;
};

/** One slim, calm line for a real clock (contract end, OPT, H-1B grace). Never red; nothing when there is no clock. */
export function ClockStrip({ clock }: { clock?: Clock }) {
  if (!clock) return null;
  const known = clock.daysLeft !== undefined;
  const text = `${clock.name}: ${known ? clock.daysLeft : "?"}${clock.totalDays === undefined ? "" : ` of ${clock.totalDays}`} days left · ${
    known ? "estimate" : (clock.missing ?? "add your start date")
  }`;
  return (
    <Link
      to={clock.href}
      className="flex min-h-11 items-center rounded-xl border border-dashed border-line-strong bg-soft px-3 text-small text-ink hover:bg-surface"
    >
      {text}
    </Link>
  );
}

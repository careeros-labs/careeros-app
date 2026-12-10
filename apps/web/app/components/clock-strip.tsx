import { Link } from "react-router";

export type Clock = {
  name: string;
  daysLeft?: number;
  totalDays?: number;
  href: string;
  missing?: string;
  /** A date in words: the clock has run out, so no count is shown. */
  endedOn?: string;
  /** The whole line in words, when the count does not fit the usual pattern. */
  words?: string;
};

/** One slim, calm line for a real clock (contract end, OPT, H-1B grace). Never red; nothing when there is no clock. */
export function ClockStrip({ clock }: { clock?: Clock }) {
  if (!clock) return null;
  const known = clock.daysLeft !== undefined;
  // Only a clock with a known total says "days left" when it does not know the count.
  const count =
    known || clock.totalDays !== undefined
      ? `${known ? clock.daysLeft : "?"}${clock.totalDays === undefined ? "" : ` of ${clock.totalDays}`} days left`
      : "?";
  const text = clock.words
    ? clock.words
    : clock.endedOn
      ? `${clock.name} ended ${clock.endedOn}`
      : `${clock.name}: ${count} · ${known ? "estimate" : (clock.missing ?? "add your start date")}`;
  return (
    <Link
      to={clock.href}
      className="flex min-h-11 items-center rounded-xl border border-dashed border-line-strong bg-soft px-3 text-small text-ink hover:bg-surface"
    >
      {text}
    </Link>
  );
}

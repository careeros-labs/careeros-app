import { useGetStatusClocks, useListContracts } from "@careeros/api-client";
import { useState } from "react";
import { Link, useLocation } from "react-router";

import { type Clock, ClockStrip } from "../components/clock-strip";
import { dateText } from "../features/money/words";
import { useDefaultProfile } from "../lib/default-profile";

const DAY = 86_400_000;
// Dates come as plain days, so both ends count whole days.
const days = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / DAY);

// Known deadlines first: clocks that ran out, then the soonest. An unknown clock never hides a known one.
// "Limit reached" (OPT jobless days) comes before everything: it needs the DSO today.
const rank = (c: Clock) => (c.words ? -2 : c.endedOn ? -1 : (c.daysLeft ?? 0));

const href = "/me/status";
const LIMIT_WORDS = "OPT jobless days: limit reached — talk to your DSO today";

/** A running legal clock (OPT jobless days, H-1B grace) with 30 days or fewer left, in words; else undefined. */
export function useLegalClockWords(): string | undefined {
  const data = useGetStatusClocks().data;
  if (data?.unemployment && data.unemployment.days_left <= 0) return LIMIT_WORDS + ".";
  const options: [number, string][] = [];
  if (data?.unemployment) {
    options.push([data.unemployment.days_left, "jobless days left on OPT"]);
  }
  if (data?.h1b_grace && !data.h1b_grace.ended) {
    options.push([data.h1b_grace.days_left, "H-1B grace days left"]);
  }
  const [left, what] =
    options.filter(([d]) => d >= 0 && d <= 30).sort((a, b) => a[0] - b[0])[0] ?? [];
  return left === undefined ? undefined : `You have ${left} ${what}.`;
}

/** The most urgent real clock (OPT, STEM, EAD, jobless days, H-1B grace, a contract end) as one calm line; nothing if none. */
export function ShellClock() {
  const status = useGetStatusClocks();
  const contracts = useListContracts();
  const onToday = useLocation().pathname === "/";
  const workStatus = useDefaultProfile().preferences.data?.work_status;
  // Fixed per visit (a lazy initial value keeps render pure); local date, not UTC.
  const [today] = useState(() => new Date().toLocaleDateString("en-CA"));
  const found: Clock[] = [];
  const unknown: Clock[] = [];
  const data = status.data;
  for (const c of data?.clocks ?? []) {
    found.push(
      c.days_left >= 0
        ? { name: c.label, daysLeft: c.days_left, href }
        : { name: c.label, daysLeft: c.days_left, endedOn: dateText(c.ends_on), href },
    );
  }
  if (data?.unemployment) {
    const { days_left, limit } = data.unemployment;
    found.push({
      name: "Days without a job on OPT",
      daysLeft: Math.max(0, days_left),
      totalDays: limit,
      words: days_left <= 0 ? LIMIT_WORDS : undefined,
      href,
    });
  }
  const grace = data?.h1b_grace;
  if (grace) {
    found.push(
      grace.ended
        ? { name: "H-1B grace", daysLeft: 0, endedOn: dateText(grace.ends_on), href }
        : { name: "H-1B grace", daysLeft: grace.days_left, totalDays: grace.total_days, href },
    );
  }
  // A person on OPT, STEM OPT or H-1B with no dates saved sees a "?" that asks for the date.
  if (data) {
    const optLike = workStatus === "opt" || workStatus === "stem_opt";
    if (optLike && !data.unemployment && !data.clocks.length) {
      unknown.push({
        name: "OPT clock",
        words: "OPT clock: unknown — add your start date",
        href,
      });
    }
    if (workStatus === "h1b" && !grace) {
      unknown.push({
        name: "H-1B grace",
        words: "H-1B grace: unknown — add your last work day",
        href,
      });
    }
  }
  for (const c of contracts.data?.items ?? []) {
    if (c.status !== "active" && c.status !== "extended") continue;
    if (!c.end_date || c.end_date < today) continue;
    found.push({
      name: c.client ? `Contract with ${c.client}` : "Contract",
      daysLeft: days(today, c.end_date),
      // An unknown or future start leaves the total out instead of guessing it.
      totalDays: c.start_date && c.start_date <= today ? days(c.start_date, c.end_date) : undefined,
      href: `/money/contracts/${c.id}`,
    });
  }
  found.sort((a, b) => rank(a) - rank(b));
  const [first, ...rest] = found.length ? found : unknown;
  if (!first) return null;
  const shown = found.length ? unknown : rest;
  // A phone has little room: a calm clock shows there only on Today. Urgent ones show everywhere.
  const urgent =
    unknown.length > 0 ||
    !!first.endedOn ||
    !!first.words ||
    (first.daysLeft !== undefined && first.daysLeft < 30);
  // Desktop: the unknown clocks are a second line. Phone: one slim line plus a tappable "+1 more".
  return (
    <div
      className={`${urgent || onToday ? "" : "max-md:hidden "}flex items-center gap-2 border-b border-line px-3 py-1 max-md:[&_a]:block max-md:[&_a]:truncate max-md:[&_a]:leading-11 md:flex-col md:items-stretch md:px-4`}
    >
      <div className="min-w-0 flex-1 md:flex-none">
        <ClockStrip clock={first} />
      </div>
      {shown.map((clock) => (
        <div key={clock.name} className="max-md:hidden">
          <ClockStrip clock={clock} />
        </div>
      ))}
      {shown.length > 0 && (
        <Link
          to={href}
          className="shrink-0 whitespace-nowrap font-medium text-primary underline md:hidden"
        >
          +{shown.length} more
        </Link>
      )}
    </div>
  );
}

import { useGetStatusClocks, useListContracts } from "@careeros/api-client";
import { useState } from "react";

import { type Clock, ClockStrip } from "../components/clock-strip";
import { dateText } from "../features/money/words";
import { useDefaultProfile } from "../lib/default-profile";

const DAY = 86_400_000;
// Dates come as plain days, so both ends count whole days.
const days = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / DAY);

// Unknown first (a "?" is calmer than a wrong date), then clocks that ran out, then the soonest.
const rank = (c: Clock) => (c.daysLeft === undefined ? -2 : c.endedOn ? -1 : c.daysLeft);

const href = "/me/status";

/** The most urgent real clock (OPT, STEM, EAD, jobless days, H-1B grace, a contract end) as one calm line; nothing if none. */
export function ShellClock() {
  const status = useGetStatusClocks();
  const contracts = useListContracts();
  const workStatus = useDefaultProfile().preferences.data?.work_status;
  // Fixed per visit (a lazy initial value keeps render pure); local date, not UTC.
  const [today] = useState(() => new Date().toLocaleDateString("en-CA"));
  const found: Clock[] = [];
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
      found.push({ name: "OPT clock", href });
    }
    if (workStatus === "h1b" && !grace) {
      found.push({ name: "H-1B grace", missing: "add your last work day", href });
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
  const clock = found[0];
  if (!clock) return null;
  return (
    <div className="border-b border-line px-3 py-1 max-sm:[&>a]:block max-sm:[&>a]:truncate max-sm:[&>a]:leading-11 md:px-4">
      <ClockStrip clock={clock} />
    </div>
  );
}

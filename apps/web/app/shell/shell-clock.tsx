import { useGetStatusClocks, useListContracts } from "@careeros/api-client";
import { useState } from "react";

import { type Clock, ClockStrip } from "../components/clock-strip";

const DAY = 86_400_000;
// Dates come as plain days (UTC), so both ends count whole UTC days.
const days = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / DAY);

/** The soonest real clock (OPT, STEM, EAD, a contract end) as one calm line under the top bar; nothing if none. */
export function ShellClock() {
  const status = useGetStatusClocks();
  const contracts = useListContracts();
  // Fixed per visit (a lazy initial value keeps render pure); a page left open past midnight is a day behind.
  const [today] = useState(() => new Date().toISOString().slice(0, 10));
  const found: Clock[] = [];
  for (const c of status.data?.clocks ?? []) {
    if (c.days_left >= 0) found.push({ name: c.label, daysLeft: c.days_left, href: "/me/status" });
  }
  const grace = status.data?.h1b_grace;
  if (grace && !grace.ended) {
    found.push({
      name: "H-1B grace",
      daysLeft: grace.days_left,
      totalDays: grace.total_days,
      href: "/me/status",
    });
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
  found.sort((a, b) => (a.daysLeft ?? 0) - (b.daysLeft ?? 0));
  const clock = found[0];
  if (!clock) return null;
  return (
    <div className="border-b border-line px-3 py-1 max-sm:[&>a]:block max-sm:[&>a]:truncate max-sm:[&>a]:leading-11 md:px-4">
      <ClockStrip clock={clock} />
    </div>
  );
}

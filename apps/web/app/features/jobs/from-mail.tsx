import type { FromMailOut, FromMailOutPage } from "@careeros/api-client";
import { useEffect, useState } from "react";

import { daysAgo } from "../../lib/days-ago";

const MINUTE_MS = 60_000;
const PAGE_WORDS: Record<NonNullable<FromMailOutPage>, string> = {
  read: "page read",
  not_readable: "page not readable",
};

/** "just now", "12 min ago", "3 h ago", then "yesterday", "3 days ago". */
export function arrivedAgo(when: string, now: Date): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - new Date(when).getTime()) / MINUTE_MS));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  return daysAgo(when, now);
}

/** The current time, moving on once a minute, so "arrived 12 min ago" stays true. */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), MINUTE_MS);
    return () => clearInterval(timer);
  }, []);
  return now;
}

/** "From mail · 3 vendors · arrived 12 min ago" for a job read from the person's own mail. */
export function FromMailLine({ fromMail }: { fromMail: FromMailOut | null | undefined }) {
  const now = useNow();
  if (!fromMail) return null;
  const arrived = `arrived ${arrivedAgo(fromMail.first_arrived_at, now)}`;
  const page = fromMail.page ? PAGE_WORDS[fromMail.page] : null;
  const parts =
    fromMail.alert_only || page
      ? ["From a job alert mail", ...(page ? [page] : []), arrived]
      : ["From mail", `${fromMail.vendors} vendor${fromMail.vendors === 1 ? "" : "s"}`, arrived];
  const names = fromMail.vendor_names.join(", ");
  return (
    <span className="text-small text-muted" title={names ? `Sent by ${names}` : undefined}>
      {parts.join(" · ")}
    </span>
  );
}

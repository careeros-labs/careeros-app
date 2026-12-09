const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const DAY_MS = 86_400_000;

/** "today", "yesterday", "3 days ago". A time in the future counts as today. */
export function daysAgo(when: string, now: Date): string {
  const days = Math.max(0, Math.floor((now.getTime() - new Date(when).getTime()) / DAY_MS));
  return relative.format(-days, "day");
}

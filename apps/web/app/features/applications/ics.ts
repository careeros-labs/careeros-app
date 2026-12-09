import type { ApplicationJobOut, RoundOut } from "@careeros/api-client";

import { safeHref } from "../../lib/safe-link";
import { FORMAT_LABELS, ROUND_TYPE_LABELS } from "./round-words";

const HOUR = 3_600_000;

// "2027-03-16T15:00:00.000Z" -> "20270316T150000Z"
const utc = (time: Date) =>
  time
    .toISOString()
    .replace(/\.\d{3}/, "")
    .replace(/[-:]/g, "");
// Control characters (tab, a lone \r, escape codes…) are dropped from every value written.
const clean = (text: string) => text.replace(/\p{Cc}/gu, "");
// Text from postings and people must never start a calendar line of its own: RFC 5545 escapes,
// backslash first, and every kind of line break becomes the two characters \n.
const escape = (text: string) =>
  clean(
    text
      .replace(/\\/g, "\\\\")
      .replace(/;/g, "\\;")
      .replace(/,/g, "\\,")
      .replace(/\r\n|\r|\n/g, "\\n"),
  );

// shortcut: folds by characters, not bytes; a long line of non-Latin text may pass 75 bytes. Count
// bytes if a calendar app complains.
function fold(line: string): string[] {
  const parts = [line.slice(0, 75)];
  for (let at = 75; at < line.length; at += 74) parts.push(` ${line.slice(at, at + 74)}`);
  return parts;
}

/** An iCalendar file for one round. The private notes stay out: calendars get shared. */
export function roundIcs(round: RoundOut, job: ApplicationJobOut, now: Date): string {
  const start = new Date(round.starts_at);
  const end = round.ends_at ? new Date(round.ends_at) : new Date(start.getTime() + HOUR);
  const link = safeHref(round.meeting_link);
  const company = job.company_name ? ` at ${job.company_name}` : "";
  const description = [
    round.with_whom && `With: ${round.with_whom}`,
    round.format && `Format: ${FORMAT_LABELS[round.format]}`,
    link && `Join: ${link}`,
  ].filter(Boolean);
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//CareerOS//Interviews//EN",
    "BEGIN:VEVENT",
    `UID:${clean(round.id)}@careeros`,
    `DTSTAMP:${utc(now)}`,
    `DTSTART:${utc(start)}`,
    `DTEND:${utc(end)}`,
    `SUMMARY:${escape(`${ROUND_TYPE_LABELS[round.round_type]}: ${job.title}${company}`)}`,
    round.location && `LOCATION:${escape(round.location)}`,
    link && `URL:${clean(link)}`,
    description.length > 0 && `DESCRIPTION:${escape(description.join("\n"))}`,
    "END:VEVENT",
    "END:VCALENDAR",
  ].filter((line): line is string => typeof line === "string" && line !== "");
  return `${lines.flatMap(fold).join("\r\n")}\r\n`;
}

/** A link the browser saves as a file; no server call needed. */
export function icsHref(round: RoundOut, job: ApplicationJobOut, now: Date): string {
  return `data:text/calendar;charset=utf-8,${encodeURIComponent(roundIcs(round, job, now))}`;
}

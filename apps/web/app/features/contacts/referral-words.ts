import type { ReferralInStatus, ReferralOut } from "@careeros/api-client";

export const REFERRAL_STATUS_LABELS: Record<ReferralInStatus, string> = {
  asked: "Asked",
  agreed: "Agreed",
  submitted: "Submitted",
  declined: "Declined",
  no_answer: "No answer",
};

const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

/** A date-only value ("2026-12-01") in words, read as that day wherever the browser is. */
export function dayText(value: string): string {
  return day.format(new Date(value));
}

/** "Senior Data Engineer" or the company the user wrote. */
export function askedFor(referral: ReferralOut): string {
  return referral.application?.job.title ?? referral.company ?? "";
}

/** Whole days from a date-only value to today (UTC). */
export function daysSince(value: string, now: Date): number {
  return Math.floor((now.getTime() - Date.parse(value)) / 86_400_000);
}

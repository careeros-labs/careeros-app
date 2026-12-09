import type {
  RoundOut,
  RoundOutFormat,
  RoundOutOutcome,
  RoundOutRoundType,
} from "@careeros/api-client";

export const ROUND_TYPE_LABELS: Record<RoundOutRoundType, string> = {
  vendor_screen: "Vendor screen",
  prime_screen: "Prime vendor screen",
  client_technical: "Client technical",
  client_coding: "Client coding",
  client_manager: "Client manager",
  client_panel: "Client panel",
  hr_final: "HR final",
  other: "Other",
};

export const FORMAT_LABELS: Record<NonNullable<RoundOutFormat>, string> = {
  phone: "Phone",
  video: "Video",
  onsite: "On-site",
};

export const OUTCOME_LABELS: Record<RoundOutOutcome, string> = {
  pending: "Pending",
  passed: "Passed",
  failed: "Failed",
};

/** The zone of this browser, e.g. America/Chicago. */
export function myZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** "Tue, Mar 16, 10:00 – 11:00 AM", in the user's zone unless another is given. */
export function whenText(round: Pick<RoundOut, "starts_at" | "ends_at">, zone?: string): string {
  const format = new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: zone,
  });
  const start = new Date(round.starts_at);
  return round.ends_at ? format.formatRange(start, new Date(round.ends_at)) : format.format(start);
}

/** "11:00 AM EST": the start in the interviewer's zone. */
export function theirTime(round: Pick<RoundOut, "starts_at" | "other_tz">): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    timeZone: round.other_tz,
    timeZoneName: "short",
  }).format(new Date(round.starts_at));
}

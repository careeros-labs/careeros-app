import {
  type RoundIn,
  RoundInFormat,
  RoundInOutcome,
  RoundInRoundType,
  type RoundOut,
} from "@careeros/api-client";

import { safeHref } from "../../lib/safe-link";

/** What the boxes hold. starts and ends are datetime-local text, in the user's own zone. */
export type RoundFields = {
  round_type: string;
  format: string;
  starts: string;
  ends: string;
  other_tz: string;
  with_whom: string;
  location: string;
  meeting_link: string;
  notes: string;
  outcome: string;
};
export type RoundErrors = Partial<Record<keyof RoundFields, string>>;

export function blankFields(zone: string): RoundFields {
  return {
    round_type: "",
    format: "",
    starts: "",
    ends: "",
    other_tz: zone,
    with_whom: "",
    location: "",
    meeting_link: "",
    notes: "",
    outcome: "pending",
  };
}

/** "2027-03-16T10:00" in this browser's zone, the format of <input type="datetime-local">. */
function localInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

export function fieldsOf(round: RoundOut): RoundFields {
  return {
    round_type: round.round_type,
    format: round.format ?? "",
    starts: localInput(round.starts_at),
    ends: localInput(round.ends_at),
    other_tz: round.other_tz,
    with_whom: round.with_whom ?? "",
    location: round.location ?? "",
    meeting_link: round.meeting_link ?? "",
    notes: round.notes ?? "",
    outcome: round.outcome,
  };
}

// A datetime-local value has no offset, so the browser reads it as the user's own time.
function moment(text: string): Date | null {
  const date = new Date(text);
  return text && !Number.isNaN(date.getTime()) ? date : null;
}

/** A result is only for a round that has started (the API refuses it before). */
export function outcomeLocked(starts: string, now: Date): boolean {
  const start = moment(starts);
  return !start || start > now;
}

/** Any zone this browser knows, aliases included, like the API's own check. */
function knownZone(zone: string): boolean {
  try {
    // Throws a RangeError for a zone it does not know.
    const known = new Intl.DateTimeFormat(undefined, { timeZone: zone }).resolvedOptions();
    return zone.trim() !== "" && known.timeZone !== "";
  } catch {
    return false;
  }
}

function pick<T extends string>(choices: Record<string, T>, value: string): T | undefined {
  return Object.values(choices).find((choice) => choice === value);
}

export function readRoundForm(
  fields: RoundFields,
  now: Date,
): { data: RoundIn } | { errors: RoundErrors } {
  const errors: RoundErrors = {};
  const roundType = pick(RoundInRoundType, fields.round_type);
  const start = moment(fields.starts);
  const end = moment(fields.ends);
  const link = fields.meeting_link.trim();
  const outcome = pick(RoundInOutcome, fields.outcome) ?? "pending";
  if (!roundType) errors.round_type = "Choose the round type.";
  if (!start) errors.starts = "Pick the start date and time.";
  if (!knownZone(fields.other_tz)) {
    errors.other_tz = "Pick a time zone from the list, e.g. America/Chicago.";
  }
  if (start && end && end <= start) errors.ends = "The end must be after the start.";
  if (link && !safeHref(link)) errors.meeting_link = "Use a full link that starts with https://.";
  if (start && outcome !== "pending" && outcomeLocked(fields.starts, now)) {
    errors.outcome = "You can save a result only after the round starts.";
  }
  if (!roundType || !start || Object.keys(errors).length > 0) return { errors };
  const text = (value: string) => value.trim() || null;
  return {
    data: {
      round_type: roundType,
      format: pick(RoundInFormat, fields.format) ?? null,
      starts_at: start.toISOString(),
      ends_at: end?.toISOString() ?? null,
      other_tz: fields.other_tz.trim(),
      outcome,
      with_whom: text(fields.with_whom),
      location: text(fields.location),
      meeting_link: text(link),
      notes: text(fields.notes),
    },
  };
}

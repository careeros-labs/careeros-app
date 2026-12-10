import type { EventInType, TimelineEventOut } from "@careeros/api-client";

import { STAGE_LABELS } from "../../lib/stages";

const at = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
// A plain day like "2026-12-20" is read in UTC, so no time zone moves it to the day before.
const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });

export const whenText = (iso: string) => at.format(new Date(iso));
export const dayText = (isoDay: string) => day.format(new Date(`${isoDay}T00:00:00Z`));

/** What one timeline row says, in plain words. */
export function eventWords(event: TimelineEventOut): string {
  switch (event.type) {
    case "stage_changed": {
      const to = event.to_stage ? STAGE_LABELS[event.to_stage] : null;
      if (!to) return "Stage changed";
      return event.from_stage
        ? `Moved from ${STAGE_LABELS[event.from_stage]} to ${to}`
        : `Moved to ${to}`;
    }
    case "round_added":
      return "Interview round added";
    case "note":
      return "Note";
    case "follow_up_sent":
      return "You sent a follow-up";
    case "reply_received":
      return "They replied";
    case "follow_up_snoozed": {
      const words = event.remind_on
        ? `Follow-up snoozed until ${dayText(event.remind_on)}`
        : "Follow-up snoozed";
      // Set by an assistant, then undone: kept in the history, no longer counted.
      return event.undone ? `${words} (undone)` : words;
    }
  }
}

/** The choices in "What happened", in the order people use them most. */
export const EVENT_CHOICES: [EventInType, string][] = [
  ["note", "Add a note"],
  ["follow_up_sent", "I sent a follow-up"],
  ["reply_received", "They replied"],
  ["follow_up_snoozed", "Snooze until…"],
];

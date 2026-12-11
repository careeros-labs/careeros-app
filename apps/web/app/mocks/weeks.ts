import type { WeeksRhythmOut } from "@careeros/api-client";

/** Fictional: a person who has not reviewed a week yet. The last week is the one in progress. */
export const NO_RHYTHM: WeeksRhythmOut = {
  weeks: [
    { week_start: "2026-11-23", state: "before" },
    { week_start: "2026-11-30", state: "before" },
    { week_start: "2026-12-07", state: "before" },
    { week_start: "2026-12-14", state: "open" },
  ],
  reviewed: 0,
  counted: 0,
  text: "No weekly review yet",
};

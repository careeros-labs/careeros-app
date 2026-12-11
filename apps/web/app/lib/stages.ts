import type { ApplicationOutStage } from "@careeros/api-client";

// The 12 application stages in plain words. A rejection is "Not selected", shown grey, never red.
export const STAGE_LABELS: Record<ApplicationOutStage, string> = {
  saved: "Saved",
  applied: "Applied",
  submitted_by_vendor: "Submitted by vendor",
  screening: "Screening",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  negotiating: "Negotiating",
  accepted: "Accepted",
  rejected: "Not selected",
  withdrawn: "Withdrawn",
  ghosted: "No reply",
};

// Five pipeline hues plus "closed" (grey), the same ones the Today board uses. A stage gets its colour once, on the heading.
export type StageHue = "saved" | "applied" | "screen" | "interview" | "offer" | "closed";
export const STAGE_HUE: Record<ApplicationOutStage, StageHue> = {
  saved: "saved",
  applied: "applied",
  submitted_by_vendor: "applied",
  screening: "screen",
  assessment: "screen",
  interview: "interview",
  offer: "offer",
  negotiating: "offer",
  accepted: "closed",
  rejected: "closed",
  withdrawn: "closed",
  ghosted: "closed",
};

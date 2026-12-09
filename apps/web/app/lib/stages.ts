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

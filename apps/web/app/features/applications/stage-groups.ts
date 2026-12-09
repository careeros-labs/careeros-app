import type { ApplicationOutStage } from "@careeros/api-client";

import { STAGE_LABELS } from "../../lib/stages";

type Stage = ApplicationOutStage;

// `satisfies` makes the type check fail when the contract adds a stage that has no tab yet.
const GROUP = {
  saved: "active",
  applied: "active",
  submitted_by_vendor: "active",
  screening: "active",
  assessment: "active",
  interview: "active",
  offer: "active",
  negotiating: "active",
  accepted: "closed",
  rejected: "closed",
  withdrawn: "closed",
  ghosted: "closed",
} as const satisfies Record<Stage, "active" | "closed">;

export type Tab = (typeof GROUP)[Stage];

export const STAGES = Object.keys(STAGE_LABELS).filter((s): s is Stage => Object.hasOwn(GROUP, s));

export function stagesIn(tab: Tab): Stage[] {
  return STAGES.filter((stage) => GROUP[stage] === tab);
}

/** The stage, or undefined for a value this client does not know (a newer API). */
export function knownStage(value: string): Stage | undefined {
  return STAGES.find((stage) => stage === value);
}

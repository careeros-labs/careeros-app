import type { ApplicationOut } from "@careeros/api-client";
import type { ReactNode } from "react";

import { STAGE_HUE, type StageHue } from "../../lib/stages";

// The stage is named once per group, on a tinted heading with a dot, never on every row (lab: applications.html).
const TINT: Record<StageHue, string> = {
  saved: "bg-stage-saved-bg text-stage-saved",
  applied: "bg-stage-applied-bg text-stage-applied",
  screen: "bg-stage-screen-bg text-stage-screen",
  interview: "bg-stage-interview-bg text-stage-interview",
  offer: "bg-stage-offer-bg text-stage-offer",
  closed: "bg-neutral-bg text-neutral",
};

export function StageHeading({
  stage,
  id,
  children,
}: {
  stage: ApplicationOut["stage"];
  id: string;
  children: ReactNode;
}) {
  return (
    <h2
      id={id}
      className={`flex items-center gap-2 rounded-lg px-3 py-1.5 font-medium ${TINT[STAGE_HUE[stage]]}`}
    >
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-current" />
      {children}
    </h2>
  );
}

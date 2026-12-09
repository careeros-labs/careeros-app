import type { ApplicationJobOut, RoundOut } from "@careeros/api-client";
import { useState } from "react";

import { DayChecklist } from "./day-checklist";

const HOUR = 3_600_000;

/** Until the round ends: the interview-day checklist. */
export function AfterRound({ round }: { round: RoundOut; job: ApplicationJobOut }) {
  const [now] = useState(() => Date.now());
  const start = Date.parse(round.starts_at);
  const end = round.ends_at ? Date.parse(round.ends_at) : start + HOUR;
  return <div className="flex flex-col gap-2">{now < end && <DayChecklist round={round} />}</div>;
}

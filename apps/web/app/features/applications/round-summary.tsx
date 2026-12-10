import type { ApplicationJobOut, ClashOut, RoundOut } from "@careeros/api-client";
import { useState } from "react";

import { SafeLink } from "../../lib/safe-link";
import { icsHref } from "./ics";
import {
  FORMAT_LABELS,
  OUTCOME_LABELS,
  ROUND_TYPE_LABELS,
  myZone,
  theirTime,
  whenText,
} from "./round-words";

const clashTime = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

function clashText(c: ClashOut): string {
  const what = c.kind === "overlap" ? "Overlaps" : "Under 30 minutes from";
  return `${what} ${c.job_title ?? "another round"} at ${clashTime.format(new Date(c.starts_at))}`;
}

/** One round in plain words: what, when (in both zones), with whom, the link and a calendar file. */
export function RoundSummary({ round, job }: { round: RoundOut; job: ApplicationJobOut }) {
  const [now] = useState(() => new Date());
  const kind = [
    ROUND_TYPE_LABELS[round.round_type],
    round.format && FORMAT_LABELS[round.format],
    OUTCOME_LABELS[round.outcome],
  ].filter(Boolean);
  return (
    <div className="flex flex-col gap-1">
      <p className="font-medium">{kind.join(" · ")}</p>
      <p>
        <time dateTime={round.starts_at}>{whenText(round)}</time>
        {round.other_tz !== myZone() && (
          <span className="text-muted"> · {theirTime(round)} for them</span>
        )}
      </p>
      {round.clashes && round.clashes.length > 0 && (
        <p className="text-small">
          <span className="rounded-full bg-warn-bg px-2 py-0.5 font-medium">Time clash</span>{" "}
          {round.clashes.map(clashText).join("; ")}. Move one if you can.
        </p>
      )}
      {round.with_whom && (
        <p>
          With <bdi>{round.with_whom}</bdi>
        </p>
      )}
      {round.location && (
        <p>
          Where: <bdi>{round.location}</bdi>
        </p>
      )}
      <p className="flex flex-wrap gap-x-4 text-small">
        {round.meeting_link && <SafeLink href={round.meeting_link}>Join the meeting</SafeLink>}
        <a
          href={icsHref(round, job, now)}
          download={`interview-${round.starts_at.slice(0, 10)}.ics`}
          className="font-medium text-primary underline"
        >
          Download .ics
        </a>
      </p>
    </div>
  );
}

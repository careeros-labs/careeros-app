import type { ApplicationJobOut, RoundOut } from "@careeros/api-client";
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
      {round.clashes?.map((other) => (
        <p key={other.id} className="text-small text-danger">
          Clashes with {ROUND_TYPE_LABELS[other.round_type]} ·{" "}
          <bdi>{other.job.company_name ?? other.job.title}</bdi> at {whenText(other)}. Move one of
          them.
        </p>
      ))}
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

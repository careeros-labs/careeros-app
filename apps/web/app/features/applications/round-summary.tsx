import {
  type ApplicationJobOut,
  type RoundOut,
  getGetRoundCalendarFileUrl,
} from "@careeros/api-client";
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
  const ahead = new Date(round.starts_at) > now;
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
      {/* Warnings only while the round is ahead: a past clash needs no action. */}
      {ahead && (round.clashes?.length || round.too_close?.length) ? (
        <p>
          <span className="rounded-full bg-warn-bg px-2 py-0.5 text-small font-medium">
            Time clash
          </span>
        </p>
      ) : null}
      {ahead &&
        round.clashes?.map((other) => (
          <p key={other.id} className="text-small text-danger">
            Clashes with {ROUND_TYPE_LABELS[other.round_type]} ·{" "}
            <bdi>{other.job.company_name ?? other.job.title}</bdi> at {whenText(other)}. Move one of
            them.
          </p>
        ))}
      {ahead &&
        round.too_close?.map((other) => (
          <p key={other.id} className="text-small">
            Less than 30 minutes from {ROUND_TYPE_LABELS[other.round_type]} ·{" "}
            <bdi>{other.job.company_name ?? other.job.title}</bdi> at {whenText(other)}: leave time
            between the calls.
          </p>
        ))}
      <p className="flex flex-wrap gap-x-4 text-small">
        {round.meeting_link && <SafeLink href={round.meeting_link}>Join the meeting</SafeLink>}
        <a
          href={icsHref(round, job, now)}
          download={`interview-${round.starts_at.slice(0, 10)}.ics`}
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Download .ics
        </a>
        <a
          href={getGetRoundCalendarFileUrl(round.id)}
          className="inline-flex min-h-11 items-center font-medium text-primary underline"
        >
          Add to calendar (.ics)
        </a>
      </p>
    </div>
  );
}

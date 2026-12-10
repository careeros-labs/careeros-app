import {
  GetInterviewPrepMinutes,
  type PrepOut,
  type PrepSkillLevel,
  type RoundOut,
  type PrepOutSayFor,
  useGetInterviewPrep,
  useListCaseStudies,
} from "@careeros/api-client";
import { useState } from "react";

import { Chip } from "../../components/chip";
import { LoadError } from "../../lib/load-error";
import { explanations } from "../evidence/explanations";
import { ROUND_TYPE_LABELS, myZone } from "./round-words";

const LENGTHS: [GetInterviewPrepMinutes, string][] = [
  [10, "10 minutes"],
  [30, "30 minutes"],
  [60, "1 hour"],
  [180, "3 hours"],
  [480, "A day"],
];

const LEVEL: Record<PrepSkillLevel, string> = {
  proven: "a confirmed story proves it",
  mentioned: "no confirmed story yet: answer honestly",
  none: "no story yet: answer honestly",
};

const SAY: Record<PrepOutSayFor, string> = {
  short: "30 seconds",
  medium: "1 minute",
  long: "2 minutes",
};

// The day the earlier round started, in the person's own time zone (as the rounds panel shows).
const askedDay = (at: string) =>
  new Intl.DateTimeFormat("en-US", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: myZone(),
  }).format(new Date(at));

function Plan({ prep }: { prep: PrepOut }) {
  const {
    skills = [],
    stories = [],
    notes = [],
    asked_before: asked = [],
    say_for: say = "long",
  } = prep;
  const studies = useListCaseStudies({ query: { enabled: stories.length > 0 } });
  if (prep.hidden) return <p>Prep is hidden while the interview is on.</p>;
  const byId = new Map((studies.data?.items ?? []).map((s) => [s.id, s]));
  return (
    <div className="flex flex-col gap-3">
      <ol aria-label="Your plan" className="flex flex-col gap-1 text-small">
        {prep.steps.map((step) => (
          <li key={step.step}>
            <strong>
              {step.minutes} min · {step.step}.
            </strong>{" "}
            {step.detail}
          </li>
        ))}
      </ol>
      {skills.length > 0 && (
        <ul aria-label="Skills the job names" className="flex flex-col gap-1 text-small">
          {skills.map((s) => (
            <li key={s.skill}>
              <bdi>{s.skill}</bdi>: {LEVEL[s.level]}
            </li>
          ))}
        </ul>
      )}
      {stories.length > 0 && (
        <ul
          aria-label={`Say it out loud in ${SAY[say]}`}
          className="flex flex-col gap-2 text-small"
        >
          {stories.map((s) => {
            const study = byId.get(s.case_study_id);
            return (
              <li key={s.case_study_id}>
                <strong dir="auto">{s.title}</strong> ({s.skills.join(", ")}):{" "}
                <span dir="auto">{study ? explanations(study)[say] : "Loading…"}</span>
              </li>
            );
          })}
        </ul>
      )}
      {asked.length > 0 && (
        <ul aria-label="Asked before at this company" className="flex flex-col gap-1 text-small">
          {asked.map((a, i) => (
            <li key={i}>
              <span dir="auto">{a.question}</span>{" "}
              <span className="text-muted">
                ({askedDay(a.asked_at)}, {ROUND_TYPE_LABELS[a.round_type]}, <bdi>{a.job_title}</bdi>
                )
              </span>
            </li>
          ))}
        </ul>
      )}
      {notes.length > 0 && (
        <ul aria-label="Your notes" className="flex flex-col gap-1 text-small">
          {notes.map((note, i) => (
            <li key={i} dir="auto">
              {note}
            </li>
          ))}
        </ul>
      )}
      <ul aria-label="Questions to ask them" className="list-disc ps-6 text-small">
        {prep.ask_them.map((q) => (
          <li key={q}>{q}</li>
        ))}
      </ul>
    </div>
  );
}

/** G3: a prep plan cut to the time you have, from your own records. Rules only, no AI. */
export function PrepPanel({ round }: { round: RoundOut }) {
  const [now] = useState(() => Date.now());
  const [minutes, setMinutes] = useState<GetInterviewPrepMinutes | null>(null);
  const prep = useGetInterviewPrep(
    round.id,
    { minutes: minutes ?? GetInterviewPrepMinutes.NUMBER_30 },
    { query: { enabled: minutes !== null } },
  );
  if (Date.parse(round.starts_at) < now) return null;
  return (
    <details className="text-small">
      <summary className="cursor-pointer">Prepare for this round</summary>
      <div className="flex flex-col gap-3 pt-2">
        <fieldset className="flex flex-wrap gap-1.5">
          <legend className="mb-1">How much time do you have?</legend>
          {LENGTHS.map(([value, label]) => (
            <Chip
              kind="choice"
              key={value}
              selected={minutes === value}
              onClick={() => setMinutes(value)}
            >
              {label}
            </Chip>
          ))}
        </fieldset>
        {minutes !== null &&
          (prep.isPending ? (
            <div aria-hidden="true" className="h-16 rounded-card bg-soft" />
          ) : prep.isError ? (
            <LoadError what="Your plan" error={prep.error} onRetry={() => void prep.refetch()} />
          ) : (
            <Plan prep={prep.data} />
          ))}
      </div>
    </details>
  );
}

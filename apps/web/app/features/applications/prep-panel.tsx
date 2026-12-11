import {
  GetInterviewPrepMinutes,
  type PrepOut,
  type PrepStar,
  type VendorScreenCard,
  type PrepSkillLevel,
  type RoundOut,
  type PrepOutSayFor,
  useCheckTakeHomeTask,
  useGetInterviewPrep,
  useListCaseStudies,
} from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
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

function Star({ star }: { star: PrepStar }) {
  return (
    <li className="flex flex-col gap-0.5">
      <strong>
        <bdi>{star.skill}</bdi>
      </strong>
      {star.gap ? (
        <>
          <span>Gap: no confirmed story yet. {star.missing}</span>
          <Link to="/evidence" className="inline-flex min-h-11 items-center text-primary underline">
            Add one in Evidence
          </Link>
        </>
      ) : (
        <>
          {(["situation", "action", "result"] as const).map(
            (part) =>
              star[part] && (
                <span key={part} dir="auto">
                  {part[0]!.toUpperCase() + part.slice(1)}: {star[part]}
                </span>
              ),
          )}
          <Link
            to={`/evidence#${star.evidence_id}`}
            className="inline-flex min-h-11 items-center text-primary underline"
          >
            See the story
          </Link>
        </>
      )}
    </li>
  );
}

function VendorCard({ card }: { card: VendorScreenCard }) {
  const facts = [
    ...card.rates.map((r) => `${r.tax_term.toUpperCase()}: ${r.text}`),
    card.work_status && `Work status: ${card.work_status}`,
    card.start_date && `Start date: ${card.start_date}`,
    card.location && `Location: ${card.location}`,
    card.rtr === "active"
      ? `Right to represent: ${card.rtr_vendor ?? "a vendor"}, until ${card.rtr_expires_on}`
      : "Right to represent: none logged for this job",
  ].filter(Boolean);
  return (
    <section
      aria-label="Vendor screen card"
      className="flex flex-col gap-1 rounded-2xl border border-line bg-surface p-3 text-small"
    >
      <h3 className="font-medium">Your answers for the vendor screen</h3>
      <ul className="flex flex-col gap-0.5">
        {facts.map((f) => (
          <li key={String(f)} dir="auto">
            {f}
          </li>
        ))}
      </ul>
      {card.missing.length > 0 && (
        <p className="text-muted">Not saved yet: {card.missing.join(", ")}</p>
      )}
    </section>
  );
}

function TaskCheck({ roundId }: { roundId: string }) {
  const [text, setText] = useState("");
  const check = useCheckTakeHomeTask();
  const result = check.data;
  return (
    <section aria-label="Take-home task check" className="flex flex-col gap-2 text-small">
      <label htmlFor={`task-${roundId}`} className="font-medium">
        Got a take-home task? Paste it here
      </label>
      <textarea
        id={`task-${roundId}`}
        value={text}
        rows={4}
        maxLength={20000}
        onChange={(event) => setText(event.target.value)}
        className="rounded-2xl border border-line-strong bg-page px-4 py-2"
      />
      <p className="text-muted">It is read for warning signs and not saved.</p>
      <SecondaryButton
        busy={check.isPending}
        onClick={() => {
          if (text.trim()) check.mutate({ roundId, data: { text } });
        }}
      >
        Check the task
      </SecondaryButton>
      {check.isError && <p role="alert">Could not check it. Try again.</p>}
      {result && (
        <output
          aria-label="Task check result"
          className="flex flex-col gap-1 rounded-2xl bg-warn-bg p-3 text-warn"
        >
          <strong>{result.line}</strong>
          <ul className="flex flex-col gap-1">
            {result.signals.map((sign) => (
              <li key={sign.code}>
                {sign.text} <q dir="auto">{sign.quote}</q>
              </li>
            ))}
          </ul>
        </output>
      )}
    </section>
  );
}

function Plan({ prep, roundId }: { prep: PrepOut; roundId: string }) {
  const {
    skills = [],
    stories = [],
    notes = [],
    asked_before: asked = [],
    likely_questions: likely = [],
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
      {prep.vendor_card && <VendorCard card={prep.vendor_card} />}
      {(prep.star ?? []).length > 0 && (
        <ul aria-label="Your stories, one per skill" className="flex flex-col gap-2 text-small">
          {prep.star?.map((star) => (
            <Star key={star.skill} star={star} />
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
      {likely.length > 0 && (
        <ul aria-label="Likely questions" className="flex flex-col gap-1 text-small">
          {likely.map((q) => (
            <li key={q.text}>
              <span dir="auto">{q.text}</span> <span className="text-muted">{q.reason}</span>
            </li>
          ))}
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
      <TaskCheck roundId={roundId} />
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
            <Plan prep={prep.data} roundId={round.id} />
          ))}
      </div>
    </details>
  );
}

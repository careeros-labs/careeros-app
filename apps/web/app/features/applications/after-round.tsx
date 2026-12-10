import {
  type ApplicationJobOut,
  type Debrief,
  type DebriefPromise,
  GetInterviewPrepMinutes,
  type QuestionMark,
  type RoundOut,
  useGetInterviewPrep,
  useGetMe,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { DayChecklist, useChangeRound } from "./day-checklist";
import { failureText } from "./round-reload";
import { RoundNotes } from "./round-notes";
import { thankYouDraft } from "./thank-you";

const HOUR = 3_600_000;
const box = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";

type Fields = {
  went_well: string;
  questions: string;
  topic: string;
  interviewer: string;
  promises: DebriefPromise[];
  // Felt weak and skill per question line, kept by the line's words.
  marks: Record<string, QuestionMark>;
};

function fieldsOf(debrief: Debrief | null | undefined): Fields {
  return {
    went_well: debrief?.went_well ?? "",
    questions: debrief?.questions ?? "",
    topic: debrief?.topic ?? "",
    interviewer: debrief?.interviewer ?? "",
    promises: debrief?.promises ?? [],
    marks: Object.fromEntries((debrief?.marks ?? []).map((m) => [m.question, m])),
  };
}

/** The question lines, trimmed, without blanks or repeats. */
function linesOf(questions: string): string[] {
  return [...new Set(questions.split("\n").map((line) => line.trim()))].filter(Boolean);
}

/** Blank boxes become null; a promise row left fully empty is dropped. */
function debriefOf(fields: Fields): Debrief {
  const blank = (text: string) => text.trim() || null;
  return {
    went_well: blank(fields.went_well),
    questions: blank(fields.questions),
    topic: blank(fields.topic),
    interviewer: blank(fields.interviewer),
    marks: linesOf(fields.questions).flatMap((question) => {
      const mark = fields.marks[question];
      const skill = mark?.skill?.trim() || null;
      return mark && (mark.weak || skill || mark.reviews)
        ? [{ question, skill, weak: mark.weak ?? false, reviews: mark.reviews ?? 0 }]
        : [];
    }),
    promises: fields.promises
      .filter((p) => p.text.trim() || p.due_on)
      .map((p) => ({ text: p.text.trim(), due_on: p.due_on || null, done: p.done ?? false })),
  };
}

function DebriefForm({ round }: { round: RoundOut }) {
  const change = useChangeRound(round);
  const [fields, setFields] = useState(() => fieldsOf(round.debrief));
  const [missing, setMissing] = useState(false);
  // Skill ideas (your skills the job names) load only once a skill box is used.
  const [wantSkills, setWantSkills] = useState(false);
  const prep = useGetInterviewPrep(
    round.id,
    { minutes: GetInterviewPrepMinutes.NUMBER_480 },
    { query: { enabled: wantSkills } },
  );
  const id = useId();
  const setMark = (question: string, part: Partial<QuestionMark>) =>
    setFields({
      ...fields,
      marks: { ...fields.marks, [question]: { ...fields.marks[question], ...part, question } },
    });
  const setPromise = (at: number, part: Partial<DebriefPromise>) =>
    setFields({
      ...fields,
      promises: fields.promises.map((p, i) => (i === at ? { ...p, ...part } : p)),
    });

  function submit(event: FormEvent) {
    event.preventDefault();
    const debrief = debriefOf(fields);
    const noWords = debrief.promises?.some((p) => !p.text);
    setMissing(Boolean(noWords));
    if (!noWords) change.mutate({ roundId: round.id, data: { debrief } });
  }

  const text = (key: "went_well" | "questions", label: string) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${key}`} className="text-small font-medium">
        {label}
      </label>
      <textarea
        id={`${id}-${key}`}
        rows={3}
        maxLength={5000}
        value={fields[key]}
        onChange={(event) => setFields({ ...fields, [key]: event.target.value })}
        className={`${box} py-2`}
      />
    </div>
  );

  return (
    <form aria-label="Debrief" noValidate onSubmit={submit} className="flex flex-col gap-3">
      {text("went_well", "What went well")}
      {text("questions", "Questions they asked (one per line)")}
      {linesOf(fields.questions).map((question) => (
        <fieldset key={question} className="flex flex-wrap items-center gap-2 text-small">
          <legend className="sr-only">{question}</legend>
          <bdi aria-hidden="true" className="min-w-48 flex-1">
            {question}
          </bdi>
          <Checkbox
            label="Felt weak"
            checked={fields.marks[question]?.weak ?? false}
            onChange={(weak) => setMark(question, { weak })}
          />
          <input
            aria-label="Skill"
            placeholder="Skill"
            list={`${id}-skills`}
            maxLength={80}
            autoComplete="off"
            value={fields.marks[question]?.skill ?? ""}
            onFocus={() => setWantSkills(true)}
            onChange={(event) => setMark(question, { skill: event.target.value })}
            className={`${box} w-40`}
          />
        </fieldset>
      ))}
      <datalist id={`${id}-skills`}>
        {(prep.data?.skills ?? []).map((s) => (
          <option key={s.skill} value={s.skill}>
            {s.skill}
          </option>
        ))}
      </datalist>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-interviewer`} className="text-small font-medium">
          Interviewer and how to reach them (optional)
        </label>
        <input
          id={`${id}-interviewer`}
          maxLength={200}
          value={fields.interviewer}
          onChange={(event) => setFields({ ...fields, interviewer: event.target.value })}
          className={box}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-topic`} className="text-small font-medium">
          One thing you talked about (goes into the thank-you note)
        </label>
        <input
          id={`${id}-topic`}
          maxLength={200}
          value={fields.topic}
          onChange={(event) => setFields({ ...fields, topic: event.target.value })}
          className={box}
        />
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-small font-medium">Promises you made</legend>
        {fields.promises.map((promise, at) => {
          const n = at + 1;
          return (
            <div key={at} className="flex flex-wrap items-center gap-2">
              <input
                aria-label={`Promise ${n}`}
                maxLength={300}
                value={promise.text}
                onChange={(event) => setPromise(at, { text: event.target.value })}
                className={`${box} min-w-48 flex-1`}
              />
              <input
                type="date"
                aria-label={`Due date for promise ${n}`}
                value={promise.due_on ?? ""}
                onChange={(event) => setPromise(at, { due_on: event.target.value || null })}
                className={box}
              />
              <Checkbox
                label="Done"
                checked={promise.done ?? false}
                onChange={(done) => setPromise(at, { done })}
              />
              <SecondaryButton
                aria-label={`Remove promise ${n}`}
                onClick={() =>
                  setFields({ ...fields, promises: fields.promises.filter((_, i) => i !== at) })
                }
              >
                Remove
              </SecondaryButton>
            </div>
          );
        })}
        {missing && (
          <p role="alert" className="text-small text-danger">
            Write what you promised, or remove it.
          </p>
        )}
        {fields.promises.length < 20 && (
          <div>
            <SecondaryButton
              onClick={() =>
                setFields({ ...fields, promises: [...fields.promises, { text: "", done: false }] })
              }
            >
              Add a promise
            </SecondaryButton>
          </div>
        )}
      </fieldset>
      <div className="flex flex-wrap items-center gap-2">
        <PrimaryButton type="submit" busy={change.isPending}>
          Save debrief
        </PrimaryButton>
        {change.isSuccess && <output>Saved.</output>}
        {change.isError && (
          <p role="alert" className="text-small text-danger">
            {failureText(change.error)}
          </p>
        )}
      </div>
    </form>
  );
}

function ThankYou({ round, job }: { round: RoundOut; job: ApplicationJobOut }) {
  const me = useGetMe();
  const [said, setSaid] = useState("");
  const id = useId();
  const draft = thankYouDraft({
    job,
    withWhom: round.with_whom,
    topic: round.debrief?.topic,
    myName: me.data?.name,
  });
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium">
        Thank-you draft
      </label>
      <p className="text-small text-muted">
        A draft only: copy it into your own email. CareerOS never sends it.
      </p>
      <textarea id={id} readOnly rows={9} value={draft} className={`${box} py-2`} />
      <div className="flex flex-wrap items-center gap-2">
        <SecondaryButton
          onClick={() =>
            navigator.clipboard.writeText(draft).then(
              () => setSaid("Copied. CareerOS never sends it."),
              () => setSaid("Could not copy. Select the text and copy it."),
            )
          }
        >
          Copy draft
        </SecondaryButton>
        <output className="text-small">{said}</output>
      </div>
    </div>
  );
}

function OpenPromises({ round }: { round: RoundOut }) {
  const [today] = useState(() => new Date().toLocaleDateString("en-CA"));
  const open = (round.debrief?.promises ?? []).filter((p) => !p.done);
  if (open.length === 0) return null;
  const day = (iso: string) =>
    new Date(`${iso}T12:00`).toLocaleDateString(undefined, {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
  return (
    <ul aria-label="Promises you made" className="flex flex-col gap-1 text-small">
      {open.map((p, at) => (
        <li key={at}>
          To do: <bdi>{p.text}</bdi>
          {p.due_on && (
            <span className={p.due_on < today ? "text-danger" : "text-muted"}>
              {" "}
              · by {day(p.due_on)}
              {p.due_on < today && " (late)"}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Before the round: the interview-day checklist. Once it has started: the debrief, the promises
 * made and a thank-you draft. */
export function AfterRound({ round, job }: { round: RoundOut; job: ApplicationJobOut }) {
  const [now] = useState(() => Date.now());
  const start = Date.parse(round.starts_at);
  const end = round.ends_at ? Date.parse(round.ends_at) : start + HOUR;
  return (
    <div className="flex flex-col gap-2">
      {now < end && <DayChecklist round={round} />}
      {now >= start && (
        <>
          <OpenPromises round={round} />
          <RoundNotes round={round} />
          <details>
            <summary className="cursor-pointer text-small font-medium">
              Debrief and thank-you note
            </summary>
            <div className="mt-2 flex flex-col gap-4">
              <DebriefForm round={round} />
              <ThankYou round={round} job={job} />
            </div>
          </details>
        </>
      )}
    </div>
  );
}

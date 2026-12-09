import {
  type ApplicationJobOut,
  type Debrief,
  type DebriefPromise,
  type RoundOut,
  RoundOutChecklistItem,
  useGetMe,
  useUpdateInterviewRound,
} from "@careeros/api-client";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { failureText, useReloadRounds } from "./round-reload";
import { thankYouDraft } from "./thank-you";

const HOUR = 3_600_000;
const box = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";

export const CHECKLIST_LABELS: Record<RoundOutChecklistItem, string> = {
  id_ready: "My photo ID is ready",
  camera_on: "My camera and microphone work",
  quiet_room: "I am in a quiet room",
  no_ai: "I use no AI during the interview",
};

/** A change to one round, sent with the version that was loaded (an older one gets 409). */
function useChangeRound(round: RoundOut) {
  const reload = useReloadRounds(round.application_id);
  return useUpdateInterviewRound({
    request: { headers: { "If-Match": `"${round.version}"` } },
    mutation: { onSettled: reload },
  });
}

function DayChecklist({ round }: { round: RoundOut }) {
  const change = useChangeRound(round);
  // While saving, show the tick the person just made.
  const ticked = (change.isPending && change.variables.data.checklist) || round.checklist || [];
  const items = Object.values(RoundOutChecklistItem);
  return (
    <details>
      <summary className="cursor-pointer text-small font-medium">
        Interview-day checklist ({ticked.length} of {items.length})
      </summary>
      <fieldset disabled={change.isPending} className="mt-2 flex flex-col gap-1">
        <legend className="sr-only">Interview-day checklist</legend>
        {items.map((item) => (
          <Checkbox
            key={item}
            label={CHECKLIST_LABELS[item]}
            checked={ticked.includes(item)}
            onChange={(on) =>
              change.mutate({
                roundId: round.id,
                data: { checklist: on ? [...ticked, item] : ticked.filter((x) => x !== item) },
              })
            }
          />
        ))}
      </fieldset>
      {change.isError && (
        <p role="alert" className="text-small text-danger">
          {failureText(change.error)}
        </p>
      )}
    </details>
  );
}

type Fields = { went_well: string; questions: string; topic: string; promises: DebriefPromise[] };

function fieldsOf(debrief: Debrief | null | undefined): Fields {
  return {
    went_well: debrief?.went_well ?? "",
    questions: debrief?.questions ?? "",
    topic: debrief?.topic ?? "",
    promises: debrief?.promises ?? [],
  };
}

/** Blank boxes become null; a promise row left fully empty is dropped. */
function debriefOf(fields: Fields): Debrief {
  const blank = (text: string) => text.trim() || null;
  return {
    went_well: blank(fields.went_well),
    questions: blank(fields.questions),
    topic: blank(fields.topic),
    promises: fields.promises
      .filter((p) => p.text.trim() || p.due_on)
      .map((p) => ({ text: p.text.trim(), due_on: p.due_on || null, done: p.done ?? false })),
  };
}

function DebriefForm({ round }: { round: RoundOut }) {
  const change = useChangeRound(round);
  const [fields, setFields] = useState(() => fieldsOf(round.debrief));
  const [missing, setMissing] = useState(false);
  const id = useId();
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
        <PrimaryButton type="submit" disabled={change.isPending}>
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

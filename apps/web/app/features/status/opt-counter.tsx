import {
  type UnemploymentOut,
  getGetStatusClocksQueryKey,
  usePutOptUnemployment,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { dateText } from "../money/words";

const box = "min-h-9 w-fit rounded-full border border-line-strong bg-surface px-3";

/** Days without a job on OPT: the person's own count, never a decision about their case. */
export function OptCounterCard({ counter }: { counter: UnemploymentOut }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        Days without a job on OPT
      </h3>
      <p>
        <span className="font-medium">
          Day {counter.days_used} of {counter.limit}
        </span>{" "}
        · {counter.days_left === 1 ? "1 day left" : `${counter.days_left} days left`}
      </p>
      {counter.warning && <p className="font-medium text-danger">{counter.warning}</p>}
      <p className="text-small">
        {counter.from_sevis && counter.sevis_as_of
          ? `From your DSO's count of ${counter.sevis_days} days on ${dateText(counter.sevis_as_of)}, plus the days since.`
          : `Counted from your OPT start on ${dateText(counter.opt_start)}.`}
      </p>
      <p className="text-small text-muted">{counter.note}</p>
      <p className="text-small text-muted">Source: {counter.source}</p>
    </article>
  );
}

export function OptCounterForm({ counter }: { counter: UnemploymentOut | null | undefined }) {
  const queryClient = useQueryClient();
  const save = usePutOptUnemployment({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getGetStatusClocksQueryKey() }),
    },
  });
  const [start, setStart] = useState(counter?.opt_start ?? "");
  const [days, setDays] = useState(counter?.sevis_days?.toString() ?? "");
  const [asOf, setAsOf] = useState(counter?.sevis_as_of ?? "");
  const [consent, setConsent] = useState(false);
  const [problem, setProblem] = useState<string>();

  function submit(event: FormEvent) {
    event.preventDefault();
    const counted = days.trim() === "" ? null : Number(days);
    if (!start) return setProblem("Enter your OPT start date.");
    if (counted !== null && !(Number.isInteger(counted) && counted >= 0 && counted <= 400)) {
      return setProblem("Days your DSO counted: a whole number from 0 to 400.");
    }
    if ((counted === null) !== (asOf === "")) {
      return setProblem("Enter the DSO's count and its date together, or neither.");
    }
    if (!consent) return setProblem("Tick the box to store these dates.");
    setProblem(undefined);
    save.mutate({
      data: {
        opt_start: start,
        ...(counted === null ? {} : { sevis_days: counted, sevis_as_of: asOf }),
        consent: true,
      },
    });
  }

  return (
    <form
      aria-label="OPT counter"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        OPT start date
        <input
          type="date"
          value={start}
          onChange={(e) => setStart(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Days your DSO counted (optional)
        <input
          inputMode="numeric"
          value={days}
          onChange={(e) => setDays(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Counted as of
        <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} className={box} />
      </label>
      <Checkbox
        label="I agree CareerOS stores these dates and this count, locked with my own key, to count my days without a job. They are never sent to an AI, and I can delete them any time."
        checked={consent}
        onChange={setConsent}
      />
      <div>
        <PrimaryButton type="submit" disabled={save.isPending}>
          Save counter
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ?? (save.isError ? "The counter could not be saved. Try again." : "")}
      </p>
    </form>
  );
}

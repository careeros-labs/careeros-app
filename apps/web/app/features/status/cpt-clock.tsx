import {
  type StatusCptOut,
  type StatusVisaGraceOut,
  getGetStatusClocksQueryKey,
  usePutCptDates,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { dateText } from "../money/words";
import { graceWords } from "./h1b-grace-line";

const box = "min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3";

/** Months of full-time CPT. 12 months or more ends OPT eligibility; a reminder, not a decision. */
export function CptCard({ cpt }: { cpt: StatusCptOut }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        Full-time CPT months
      </h3>
      <p>
        <span className="font-medium">
          {cpt.months_used} of {cpt.limit_months} months
        </span>{" "}
        · started {dateText(cpt.cpt_start)}
        {cpt.cpt_end ? `, ended ${dateText(cpt.cpt_end)}` : ""}
      </p>
      {cpt.days_left !== null && cpt.days_left >= 0 && (
        <p>
          {cpt.days_left === 1 ? "1 day" : `${cpt.days_left} days`} until {cpt.limit_months} months
          ({dateText(cpt.reaches_limit_on)})
        </p>
      )}
      {cpt.warning && <p className="font-medium">{cpt.warning}</p>}
      {cpt.eligibility_note && <p className="font-medium text-danger">{cpt.eligibility_note}</p>}
      <p className="text-small text-muted">
        Source:{" "}
        <a
          href={cpt.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex min-h-11 items-center underline"
        >
          {cpt.source}
        </a>
      </p>
    </article>
  );
}

export function CptForm({ cpt }: { cpt: StatusCptOut | null | undefined }) {
  const queryClient = useQueryClient();
  const save = usePutCptDates({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getGetStatusClocksQueryKey() }),
    },
  });
  const [start, setStart] = useState(cpt?.cpt_start ?? "");
  const [end, setEnd] = useState(cpt?.cpt_end ?? "");
  const [consent, setConsent] = useState(false);
  const [problem, setProblem] = useState<string>();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!start) return setProblem("Enter the day your full-time CPT started.");
    if (end && end < start) return setProblem("The end date is before the start date.");
    if (!consent) return setProblem("Tick the box to store these dates.");
    setProblem(undefined);
    save.mutate({ data: { cpt_start: start, ...(end ? { cpt_end: end } : {}), consent: true } });
  }

  return (
    <form
      aria-label="CPT dates"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        Full-time CPT start date
        <input
          type="date"
          value={start}
          onChange={(e) => setStart(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Full-time CPT end date (leave empty if it is still going)
        <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className={box} />
      </label>
      <p className="text-small text-muted">
        Only full-time CPT counts. Part-time CPT does not. CareerOS keeps one full-time CPT period:
        saving again replaces it.
      </p>
      <Checkbox
        label="I agree CareerOS stores these dates, locked with my own key, to count my CPT months. They are never sent to an AI, and I can delete them any time."
        checked={consent}
        onChange={setConsent}
      />
      <div>
        <PrimaryButton type="submit" busy={save.isPending}>
          Save CPT dates
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ?? (save.isError ? "The dates could not be saved. Try again." : "")}
      </p>
    </form>
  );
}

/** TN or E-3 grace period: calm words, an estimate (8 CFR 214.1(l)(2)). */
export function VisaGraceCard({ grace }: { grace: StatusVisaGraceOut }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        {grace.kind === "tn" ? "TN" : "E-3"} grace period
      </h3>
      <p className="font-medium">
        {graceWords(grace)}
        {grace.ended && ". Talk to an immigration lawyer about what comes next."}
      </p>
      {grace.warning && <p className="font-medium">{grace.warning}</p>}
      <p className="text-small text-muted">
        {grace.note} Source:{" "}
        <a
          href={grace.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex min-h-11 items-center underline"
        >
          {grace.source}
        </a>
      </p>
      <p className="text-small text-muted">
        Change your last day of work in Me, under Work status.
      </p>
    </article>
  );
}

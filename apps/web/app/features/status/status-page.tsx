import {
  type H1bGraceOut,
  type StatusClock,
  type StatusDeadlineOffer,
  type StatusReportingReminder,
  type StatusRuleNotice,
  getGetStatusClocksQueryKey,
  useConfirmLegalCore,
  useDeleteStatusDates,
  useGetStatusClocks,
  usePutStatusDate,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type RefObject, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";
import { dateText } from "../money/words";
import { graceWords } from "./h1b-grace-line";
import { CptCard, CptForm, VisaGraceCard } from "./cpt-clock";
import { OptCounterCard, OptCounterForm } from "./opt-counter";

const KINDS: Record<StatusClock["kind"], string> = {
  ead_end: "EAD end date",
  opt_end: "OPT end date",
  stem_opt_end: "STEM OPT end date",
};
const KIND_KEYS = Object.keys(KINDS) as StatusClock["kind"][];

function daysText(days: number) {
  if (days < 0) return "This date has passed";
  if (days === 0) return "Ends today";
  return days === 1 ? "1 day left" : `${days} days left`;
}

function useReload() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: getGetStatusClocksQueryKey() });
}

function ClockCard({ clock }: { clock: StatusClock }) {
  const id = useId();
  const reload = useReload();
  const save = usePutStatusDate({ mutation: { onSettled: reload } });
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        {clock.label}
      </h3>
      <p>
        {dateText(clock.ends_on)} · <span className="font-medium">{daysText(clock.days_left)}</span>
      </p>
      {clock.warning && <p className="font-medium">{clock.warning}</p>}
      {clock.act && <p className="font-medium text-danger">{clock.act}</p>}
      <p className="text-small text-muted">Source: {clock.source}</p>
      {clock.needs_confirm && (
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <p>Is this date still right?</p>
          <SecondaryButton
            busy={save.isPending}
            onClick={() =>
              save.mutate({
                kind: clock.kind,
                data: { ends_on: clock.ends_on, consent: true },
              })
            }
          >
            Yes, still right
          </SecondaryButton>
        </div>
      )}
    </article>
  );
}

/** H-1B grace period: calm words, never an alarm. An estimate (8 CFR 214.1(l)(2)). */
function GraceCard({ grace }: { grace: H1bGraceOut }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        H-1B grace period
      </h3>
      <p className="font-medium">
        {graceWords(grace)}
        {grace.ended && ". Talk to an immigration lawyer about what comes next."}
      </p>
      <p className="text-small text-muted">
        {grace.note} Source: {grace.source}
      </p>
      <p className="text-small text-muted">
        Change your last day of work in Me, under Work status.
      </p>
    </article>
  );
}

/** Only an offer: nothing changes until the person chooses. */
function DeadlineOffer({ offer }: { offer: StatusDeadlineOffer }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-1 rounded-2xl bg-soft p-4">
      <h2 id={id} className="font-semibold">
        Shorter than a typical search
      </h2>
      <p>
        {offer.label} {offer.days_left === 0 ? "ends today" : `in ${offer.days_left} days`}, and a
        typical search takes about {offer.typical_days} days ({offer.as_of}). You may want a plan
        for the shorter time.
      </p>
      <p className="text-small text-muted">
        Source:{" "}
        <a
          href={offer.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex min-h-11 items-center underline"
        >
          {offer.source}
        </a>
      </p>
    </section>
  );
}

/** STEM OPT: a new job starts a short window to tell the DSO. Calm words, an estimate. */
function ReportingCard({ reminder }: { reminder: StatusReportingReminder }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        {reminder.label}
      </h3>
      <p>Job started {dateText(reminder.start_date)}</p>
      <p className="font-medium">
        {reminder.days_left < 0
          ? `The 10 days ended ${dateText(reminder.due_on)}. Tell your DSO now if you have not.`
          : `${daysText(reminder.days_left)} (by ${dateText(reminder.due_on)})`}
      </p>
      <p>{reminder.act}</p>
      <p className="text-small text-muted">
        Source:{" "}
        <a
          href={reminder.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex min-h-11 items-center underline"
        >
          {reminder.source}
        </a>
      </p>
    </article>
  );
}

/** A rule that touches the work status changed state after it was saved: ask again. Nothing is
 * blanked meanwhile. */
function StatusAskAgain({ changedOn }: { changedOn: string | null | undefined }) {
  const id = useId();
  const queryClient = useQueryClient();
  const confirm = useConfirmLegalCore({
    mutation: {
      onSuccess: () => queryClient.invalidateQueries({ queryKey: getGetStatusClocksQueryKey() }),
    },
  });
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-2 rounded-2xl border border-line p-4"
    >
      <h2 id={id} className="font-semibold">
        Is your work status still true?
      </h2>
      <p>
        A rule that touches your work status changed on{" "}
        {changedOn ? dateText(changedOn) : "a recent day"}. Check that your status in your profile
        is still right.
      </p>
      {confirm.isError && (
        <p role="alert" className="text-small text-danger">
          Could not save. Try again.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <PrimaryButton disabled={confirm.isPending} onClick={() => confirm.mutate()}>
          Still true
        </PrimaryButton>
        <Link to="/me" className="inline-flex min-h-11 items-center font-medium underline">
          Change it in your profile
        </Link>
      </div>
    </section>
  );
}

const NOTICE_TITLES: Record<StatusRuleNotice["state"], string> = {
  proposed: "Proposed rule",
  final_not_in_force: "Final rule, not in force yet",
  court_blocked: "Rule blocked by a court",
};

/** A rule that is not in force yet: dated words and a link, never a number in a clock. */
function RuleNoticeCard({ notice }: { notice: StatusRuleNotice }) {
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className="flex flex-col gap-1 rounded-2xl border border-line p-4"
    >
      <h3 id={id} className="font-semibold">
        {NOTICE_TITLES[notice.state]}, {dateText(notice.published)}
      </h3>
      <p>{notice.note}</p>
      <p className="text-small text-muted">
        Source:{" "}
        <a
          href={notice.source_url}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-flex min-h-11 items-center underline"
        >
          {notice.source}
        </a>{" "}
        ·{" "}
        {notice.checked_on ? `read ${dateText(notice.checked_on)}` : "not checked by a person yet"}
      </p>
    </article>
  );
}

function AddDate({ firstField }: { firstField: RefObject<HTMLSelectElement | null> }) {
  const reload = useReload();
  const save = usePutStatusDate({ mutation: { onSettled: reload } });
  const [kind, setKind] = useState<StatusClock["kind"]>("ead_end");
  const [endsOn, setEndsOn] = useState("");
  const [consent, setConsent] = useState(false);
  const [problem, setProblem] = useState<string>();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!endsOn) return setProblem("Enter the end date.");
    if (!consent) return setProblem("Tick the box to store this date.");
    setProblem(undefined);
    save.mutate({ kind, data: { ends_on: endsOn, consent: true } });
  }

  return (
    <form
      aria-label="Add a date"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        Which date
        <select
          ref={firstField}
          value={kind}
          onChange={(e) => setKind(KIND_KEYS.find((k) => k === e.target.value) ?? "ead_end")}
          className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
        >
          {KIND_KEYS.map((k) => (
            <option key={k} value={k}>
              {KINDS[k]}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1">
        End date
        <input
          type="date"
          value={endsOn}
          onChange={(e) => setEndsOn(e.target.value)}
          className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
        />
      </label>
      <Checkbox
        label="I agree CareerOS stores this date, locked with my own key, to count the days left. It is never sent to an AI, and I can delete it any time."
        checked={consent}
        onChange={setConsent}
      />
      <div>
        <PrimaryButton type="submit" busy={save.isPending}>
          Save date
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ?? (save.isError ? "The date could not be saved. Try again." : "")}
      </p>
    </form>
  );
}

function DeleteAll({ onDeleted }: { onDeleted: () => void }) {
  const reload = useReload();
  const ask = useAskFirst();
  const remove = useDeleteStatusDates({ mutation: { onSettled: reload } });
  if (!ask.asking) {
    return (
      <SecondaryButton ref={ask.askRef} onClick={ask.ask}>
        Delete all my dates
      </SecondaryButton>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p>Delete every date you stored here?</p>
      <PrimaryButton
        busy={remove.isPending}
        onClick={() => remove.mutate(undefined, { onSuccess: onDeleted })}
        onKeyDown={ask.keepOnEscape}
      >
        Yes, delete all
      </PrimaryButton>
      <SecondaryButton ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
        Keep them
      </SecondaryButton>
    </div>
  );
}

/** S58: the person's own permit end dates and how many days are left. Not legal advice. */
export function StatusPage() {
  const status = useGetStatusClocks();
  const addFirst = useRef<HTMLSelectElement>(null);
  let body;
  if (status.isPending) {
    body = <div aria-hidden="true" className="h-40 rounded-card bg-soft" />;
  } else if (status.isError) {
    body = (
      <LoadError what="Your dates" error={status.error} onRetry={() => void status.refetch()} />
    );
  } else {
    const data = status.data;
    body = (
      <>
        {data.rules_may_have_changed && (
          <output className="block rounded-2xl bg-soft p-3 font-medium">
            The rules may have changed since we last checked them. Check with your DSO.
          </output>
        )}
        <div className="text-small text-muted">
          <p>{data.note}</p>
          <p>Rules checked {dateText(data.checked)}.</p>
        </div>
        {data.work_status_needs_confirm && (
          <StatusAskAgain changedOn={data.work_status_rule_changed_on} />
        )}
        {data.deadline_offer && <DeadlineOffer offer={data.deadline_offer} />}
        {data.h1b_grace && <GraceCard grace={data.h1b_grace} />}
        {data.visa_grace && <VisaGraceCard grace={data.visa_grace} />}
        {data.reporting?.map((reminder) => (
          <ReportingCard key={reminder.start_date} reminder={reminder} />
        ))}
        {data.rule_notices?.map((notice) => (
          <RuleNoticeCard key={notice.id} notice={notice} />
        ))}
        {data.clocks.length === 0 ? (
          <p>No dates stored. Add one below if you want a countdown.</p>
        ) : (
          <div className="flex flex-col gap-3">
            {data.clocks.map((clock) => (
              <ClockCard key={clock.id} clock={clock} />
            ))}
          </div>
        )}
        <AddDate firstField={addFirst} />
        <h2 className="text-h2 font-semibold">Days without a job on OPT</h2>
        {data.unemployment && <OptCounterCard counter={data.unemployment} />}
        <OptCounterForm key={data.unemployment?.version ?? 0} counter={data.unemployment} />
        <h2 className="text-h2 font-semibold">Months of full-time CPT</h2>
        {data.cpt && <CptCard cpt={data.cpt} />}
        <CptForm key={`${data.cpt?.cpt_start}${data.cpt?.cpt_end}`} cpt={data.cpt} />
        {/* Delete all goes away with the dates, so the focus starts the form to add one again. */}
        {(data.clocks.length > 0 || data.unemployment || data.cpt) && (
          <DeleteAll onDeleted={() => addFirst.current?.focus()} />
        )}
      </>
    );
  }
  return (
    <>
      <PageHeader
        title="Work permit dates"
        purpose="Your EAD and OPT end dates, and how many days are left. Only you can see them."
      />
      <div className="flex max-w-2xl flex-col gap-4">{body}</div>
    </>
  );
}

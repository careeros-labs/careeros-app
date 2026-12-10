import {
  ApiError,
  type ErrorOut,
  type HiringSignalIn,
  type HiringSignalListOut,
  type HiringSignalOut,
  getListSignalsQueryKey,
  useCreateSignal,
  useDeleteSignal,
  useListSignals,
} from "@careeros/api-client";
import { type UseQueryResult, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";

// shortcut: shows the newest 50 of each list; add "Show more" with the cursor when people have more.
const AWARDS = { kind: "award", limit: 50 } as const;
const MINE = { kind: "mine", limit: 50 } as const;
const day = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });

// True when the API refused the link field itself (details.fields[].loc names it).
function linkRefused(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.status !== 422) return false;
  const details = error.details as { fields?: { loc?: unknown[] }[] } | undefined;
  return (details?.fields ?? []).some((f) => f.loc?.includes("source_url"));
}
const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

// The amount as the source gave it, only made easier to read.
const amount = (value: string) =>
  Number.isFinite(Number(value)) ? dollars.format(Number(value)) : value;

function AwardItem({ signal }: { signal: HiringSignalOut }) {
  const facts = [
    signal.amount_usd && amount(signal.amount_usd),
    signal.happened_on && `awarded ${day.format(new Date(signal.happened_on))}`,
  ].filter(Boolean);
  return (
    <li className="flex flex-col gap-1 rounded-card border border-line p-4">
      <h3 className="font-semibold">
        <bdi>{signal.company}</bdi>
      </h3>
      <p>
        <bdi>{signal.summary}</bdi>
      </p>
      <p className="text-small text-muted">
        {facts.join(" · ")}
        {signal.source_url && (
          <>
            {facts.length > 0 && " · "}
            <a
              href={signal.source_url}
              target="_blank"
              rel="noreferrer"
              className="text-primary underline"
            >
              See it on usaspending.gov
            </a>
          </>
        )}
      </p>
    </li>
  );
}

function MineItem({ signal, refresh }: { signal: HiringSignalOut; refresh: () => void }) {
  const [asking, setAsking] = useState(false);
  const remove = useDeleteSignal({ mutation: { onSuccess: refresh } });
  return (
    <li className="flex flex-col gap-1 rounded-card border border-line p-4">
      <h3 className="font-semibold">
        <bdi>{signal.company}</bdi>
      </h3>
      <p>
        <bdi>{signal.summary}</bdi>
      </p>
      <p className="text-small text-muted">
        {signal.happened_on && day.format(new Date(signal.happened_on))}
        {signal.happened_on && signal.source_url && " · "}
        {signal.source_url && (
          <a href={signal.source_url} target="_blank" rel="noreferrer" className="underline">
            Source
          </a>
        )}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {asking ? (
          <>
            <span>Delete this signal?</span>
            <PrimaryButton
              busy={remove.isPending}
              onClick={() => remove.mutate({ signalId: signal.id })}
            >
              Yes, delete
            </PrimaryButton>
            <SecondaryButton onClick={() => setAsking(false)}>Keep it</SecondaryButton>
          </>
        ) : (
          <SecondaryButton onClick={() => setAsking(true)}>
            Delete<span className="sr-only"> {signal.company}</span>
          </SecondaryButton>
        )}
        {remove.isError && <p role="alert">Could not delete. Try again.</p>}
      </div>
    </li>
  );
}

function NoteForm({ refresh }: { refresh: () => void }) {
  const [problem, setProblem] = useState("");
  const create = useCreateSignal({
    mutation: {
      onSuccess: () => {
        setProblem("");
        refresh();
      },
      onError: (error) =>
        setProblem(
          linkRefused(error)
            ? "Check the link: it must start with http:// or https://."
            : error instanceof ApiError && error.status === 422
              ? "Check what you typed and try again."
              : "Could not save. Try again.",
        ),
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const read = (name: string) => String(new FormData(form).get(name) ?? "").trim();
    const data: HiringSignalIn = { company: read("company"), summary: read("summary") };
    if (!data.company || !data.summary) return setProblem("Add the company and what happened.");
    if (read("source_url")) data.source_url = read("source_url");
    if (read("happened_on")) data.happened_on = read("happened_on");
    create.mutate({ data }, { onSuccess: () => form.reset() });
  }

  const field = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
  return (
    <form aria-label="Note a signal" onSubmit={submit} className="flex max-w-xl flex-col gap-3">
      <label className="flex flex-col gap-1">
        Company
        <input name="company" maxLength={200} className={field} />
      </label>
      <label className="flex flex-col gap-1">
        What happened
        <input name="summary" maxLength={500} className={field} />
      </label>
      <label className="flex flex-col gap-1">
        Link (optional)
        <input name="source_url" type="url" maxLength={500} className={field} />
      </label>
      <label className="flex flex-col gap-1">
        Date (optional)
        <input name="happened_on" type="date" className={field} />
      </label>
      {problem && <p role="alert">{problem}</p>}
      <PrimaryButton type="submit" busy={create.isPending}>
        Save signal
      </PrimaryButton>
    </form>
  );
}

function SignalList({
  label,
  query,
  empty,
  children,
}: {
  label: string;
  query: UseQueryResult<HiringSignalListOut, ErrorOut>;
  empty: string;
  children: (signal: HiringSignalOut) => ReactNode;
}) {
  if (query.isPending) return <p className="text-muted">Loading…</p>;
  if (query.isError)
    return <LoadError what={label} error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0) return <p className="text-muted">{empty}</p>;
  return (
    <ul aria-label={label} className="flex flex-col gap-3">
      {query.data.items.map(children)}
    </ul>
  );
}

/** Early hiring signals, kept apart from jobs: public contract awards and the ones you noted. */
export function BeforePostedPage() {
  const queryClient = useQueryClient();
  const awards = useListSignals(AWARDS);
  const mine = useListSignals(MINE);
  const refresh = () =>
    void queryClient.invalidateQueries({ queryKey: getListSignalsQueryKey(MINE) });
  return (
    <>
      <PageHeader
        title="Before it is posted"
        purpose="Signs that a company may hire soon. These are not jobs and never show up as jobs."
      />
      <p className="mb-6 max-w-2xl font-medium">
        A signal, not a job. A company that wins a contract may need people for it; when, or
        whether, is not known.
      </p>
      <div className="flex max-w-3xl flex-col gap-8">
        <section aria-labelledby="awards-heading" className="flex flex-col gap-3">
          <h2 id="awards-heading" className="text-h2 font-semibold">
            Public contract awards
          </h2>
          <p className="text-muted">New US federal IT-services awards, from usaspending.gov.</p>
          <SignalList label="Public contract awards" query={awards} empty="No awards yet.">
            {(signal) => <AwardItem key={signal.id} signal={signal} />}
          </SignalList>
        </section>
        <section aria-labelledby="mine-heading" className="flex flex-col gap-3">
          <h2 id="mine-heading" className="text-h2 font-semibold">
            Signals you noted
          </h2>
          <SignalList
            label="Signals you noted"
            query={mine}
            empty="None yet. Note news, a talk or a funding round below."
          >
            {(signal) => <MineItem key={signal.id} signal={signal} refresh={refresh} />}
          </SignalList>
          <NoteForm refresh={refresh} />
        </section>
      </div>
    </>
  );
}

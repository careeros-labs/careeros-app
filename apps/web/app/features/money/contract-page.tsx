import {
  type ContractOut,
  type ContractPatch,
  type TermOut,
  useExtendContract,
  useGetContract,
  useGetContractTerms,
  useListReminders,
  useUpdateContract,
  useUpdateContractTerms,
} from "@careeros/api-client";
import { type FormEvent, useEffect, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { serverReason } from "../../lib/server-reason";
import { InsuranceSection } from "./insurance-section";
import { InvoicesTab } from "./invoices-tab";
import { MsaScan } from "./msa-scan";
import { RunwaySection } from "./runway";
import { StartCheck } from "./start-check";
import { TimesheetsSection } from "./timesheets-section";
import { WarmContacts } from "./warm-contacts";
import {
  CONTRACT_STATUS_LABELS,
  OVER_STATUSES,
  TERM_STATE_LABELS,
  dateText,
  endText,
  ifMatch,
  payText,
  useReloadMoney,
} from "./words";

const input = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";
const box = "flex flex-col gap-3 rounded-2xl border border-line p-4";
const STATES = Object.keys(TERM_STATE_LABELS) as TermOut["state"][];
const ENDINGS: NonNullable<ContractPatch["status"]>[] = ["ended", "cut_early", "converted"];

function TermsSection({ contractId, version }: { contractId: string; version: number }) {
  const terms = useGetContractTerms(contractId);
  const reload = useReloadMoney();
  // Set at once (isPending only turns true a moment later), so a fast second change waits.
  const saving = useRef(false);
  const update = useUpdateContractTerms({
    request: { headers: ifMatch(version) },
    mutation: { onSettled: reload },
  });
  if (terms.isPending) return <p>Loading the terms…</p>;
  if (terms.isError) return <p role="alert">The terms could not be loaded.</p>;
  const { items, checked, to_ask, note } = terms.data;
  return (
    <section aria-labelledby="terms-heading" className={box}>
      <h2 id="terms-heading" className="text-h2 font-semibold">
        Contract terms
      </h2>
      <p className="text-muted">{note}</p>
      <p aria-live="polite">
        {checked} of {items.length} checked{to_ask ? ` · ${to_ask} to ask` : ""}
      </p>
      <ul className="flex flex-col gap-3">
        {items.map((term) => (
          <li key={term.item} className="flex flex-col gap-1">
            <label htmlFor={`term-${term.item}`} className="font-medium">
              {term.label}
            </label>
            <p id={`term-${term.item}-hint`} className="text-small text-muted">
              {term.what_to_check}
            </p>
            <select
              id={`term-${term.item}`}
              aria-describedby={`term-${term.item}-hint`}
              value={term.state}
              // One change at a time: the next one must carry the version the first one makes.
              aria-disabled={update.isPending}
              onChange={(e) => {
                if (saving.current) return;
                saving.current = true;
                update.mutate(
                  {
                    contractId,
                    data: { items: { [term.item]: e.target.value as TermOut["state"] } },
                  },
                  { onSettled: () => (saving.current = false) },
                );
              }}
              className={`${input} self-start`}
            >
              {STATES.map((s) => (
                <option key={s} value={s}>
                  {TERM_STATE_LABELS[s]}
                </option>
              ))}
            </select>
          </li>
        ))}
      </ul>
      {update.isError && (
        <p role="alert" className="text-danger">
          {serverReason(update.error, "The change was not saved. Try again.")}
        </p>
      )}
    </section>
  );
}

function ExtendForm({ contract }: { contract: ContractOut }) {
  const titleId = useId();
  const reload = useReloadMoney();
  const [end, setEnd] = useState("");
  const [rate, setRate] = useState("");
  const [from, setFrom] = useState("");
  const extend = useExtendContract({
    request: { headers: ifMatch(contract.version) },
    mutation: {
      onSuccess: () => [setEnd, setRate, setFrom].forEach((set) => set("")),
      onSettled: reload,
    },
  });
  function save(event: FormEvent) {
    event.preventDefault();
    extend.mutate({
      contractId: contract.id,
      data: { end_date: end, rate_amount: rate.trim() || null, from_date: from || null },
    });
  }
  return (
    <form aria-labelledby={titleId} onSubmit={save} className={box}>
      <h2 id={titleId} className="text-h2 font-semibold">
        Extend the contract
      </h2>
      <label className="flex flex-col gap-1">
        <span className="font-medium">New end date</span>
        <input
          type="date"
          required
          value={end}
          onChange={(e) => setEnd(e.target.value)}
          className={input}
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="font-medium">New rate (optional)</span>
        <input
          inputMode="decimal"
          value={rate}
          onChange={(e) => setRate(e.target.value)}
          className={input}
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className="font-medium">New rate starts on (optional)</span>
        <input
          type="date"
          value={from}
          onChange={(e) => setFrom(e.target.value)}
          className={input}
        />
      </label>
      {extend.isError && (
        <p role="alert" className="text-danger">
          {serverReason(extend.error, "Not saved. Try again.")}
        </p>
      )}
      <PrimaryButton type="submit" busy={extend.isPending}>
        Save extension
      </PrimaryButton>
    </form>
  );
}

function EndForm({ contract }: { contract: ContractOut }) {
  const titleId = useId();
  const reload = useReloadMoney();
  const [status, setStatus] = useState<(typeof ENDINGS)[number]>("ended");
  const [reason, setReason] = useState("");
  // Ending cannot be undone (an ended contract cannot be extended), so it is asked twice, also
  // when Enter is pressed in a field. Focus follows the question in and out.
  const [confirming, setConfirming] = useState(false);
  const [askedOnce, setAskedOnce] = useState(false);
  const yesButton = useRef<HTMLButtonElement>(null);
  const endButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (confirming) yesButton.current?.focus();
    else if (askedOnce) endButton.current?.focus();
  }, [confirming, askedOnce]);
  function ask(on: boolean) {
    setConfirming(on);
    setAskedOnce(true);
  }
  const update = useUpdateContract({
    request: { headers: ifMatch(contract.version) },
    mutation: { onSettled: reload },
  });
  function save(event: FormEvent) {
    event.preventDefault();
    if (!confirming) {
      ask(true);
      return;
    }
    update.mutate({ contractId: contract.id, data: { status, end_reason: reason.trim() || null } });
  }
  return (
    <form aria-labelledby={titleId} onSubmit={save} className={box}>
      <h2 id={titleId} className="text-h2 font-semibold">
        End the contract
      </h2>
      <label className="flex flex-col gap-1">
        <span className="font-medium">How it ended</span>
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value as (typeof ENDINGS)[number])}
          className={input}
        >
          {ENDINGS.map((s) => (
            <option key={s} value={s}>
              {CONTRACT_STATUS_LABELS[s]}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1">
        <span className="font-medium">Reason (optional)</span>
        <input value={reason} onChange={(e) => setReason(e.target.value)} className={input} />
      </label>
      {update.isError && (
        <p role="alert" className="text-danger">
          {serverReason(update.error, "Not saved. Try again.")}
        </p>
      )}
      {confirming ? (
        <fieldset className="flex flex-col gap-2 rounded-xl bg-soft p-3">
          <legend className="font-medium">
            End the contract with <bdi>{contract.client ?? "this client"}</bdi>? You cannot extend
            it after.
          </legend>
          <div className="flex gap-2">
            <PrimaryButton ref={yesButton} type="submit" busy={update.isPending}>
              Yes, end it
            </PrimaryButton>
            <SecondaryButton onClick={() => ask(false)}>Keep it open</SecondaryButton>
          </div>
        </fieldset>
      ) : (
        <SecondaryButton ref={endButton} onClick={() => ask(true)}>
          End the contract
        </SecondaryButton>
      )}
    </form>
  );
}

/** One contract: its facts, the term checklist, extending it and ending it. Lives in the
 * Contract tab of its application. */
export function ContractDetail({ contractId }: { contractId: string }) {
  const contract = useGetContract(contractId);
  const reminders = useListReminders();
  if (contract.isPending) {
    return (
      <div aria-busy="true" className="h-40 rounded-card bg-soft">
        <span className="sr-only">Loading the contract</span>
      </div>
    );
  }
  if (isForbidden(contract.error)) return <NoAccess />;
  if (contract.isError) return <p role="alert">This contract could not be loaded.</p>;
  const c = contract.data;
  const rate = c.rate_history.at(-1);
  const coming = (reminders.data?.items ?? []).filter((r) => r.contract_id === c.id);
  const over = OVER_STATUSES.includes(c.status);
  const facts = [
    c.vendor_chain.length ? c.vendor_chain.join(" → ") : null,
    c.start_date && `Started ${dateText(c.start_date)}`,
    endText(c),
    rate && payText(rate.amount, rate.period),
    c.net_days != null && `paid net ${c.net_days}`,
  ].filter(Boolean);
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <h3 className="text-h2 font-semibold">
        <bdi>{c.client ?? "Client unknown"}</bdi>
      </h3>
      <section aria-label="Facts" className="flex flex-col gap-1">
        <p>
          <span className="rounded-full bg-soft px-2 font-medium">
            {CONTRACT_STATUS_LABELS[c.status]}
          </span>
        </p>
        <p>
          <bdi>{facts.join(" · ")}</bdi>
        </p>
        {c.end_reason && (
          <p>
            Reason: <bdi>{c.end_reason}</bdi>
          </p>
        )}
        {c.rate_history.length > 1 && (
          <p className="text-small text-muted">
            Rate history:{" "}
            {c.rate_history
              .map(
                (r) =>
                  `${payText(r.amount, r.period)}${r.from_date ? ` from ${dateText(r.from_date)}` : ""}`,
              )
              .join(", ")}
          </p>
        )}
      </section>
      {coming.length > 0 && (
        <section aria-label="Coming up" className="rounded-2xl bg-soft p-4">
          <h4 className="font-semibold">Coming up</h4>
          <ul className="list-disc pl-5">
            {coming.map((r) => (
              <li key={`${r.contract_id}-${r.days_before}`}>
                {dateText(r.due_on)}: <bdi>{r.message}</bdi>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!over && <StartCheck contractId={c.id} />}
      {!over && <RunwaySection contractId={c.id} />}
      <TermsSection contractId={c.id} version={c.version} />
      <MsaScan />
      <TimesheetsSection contractId={c.id} />
      <InvoicesTab contractId={c.id} />
      <WarmContacts contract={c} />
      <InsuranceSection contractId={c.id} />
      {!over && <ExtendForm contract={c} />}
      {!over && <EndForm contract={c} />}
    </div>
  );
}

import { type RunwayStepOut, useGetContractRunway, useListContracts } from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { dateText, todayUtc } from "./words";

const SHOW_FROM_WEEKS = 8;

/** The steps the person ticked, kept in this browser only: the plan itself stores nothing. */
function useDone(contractId: string) {
  const key = `careeros.runway.${contractId}`;
  const [done, setDone] = useState<string[]>(() => {
    try {
      const saved: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
      return Array.isArray(saved) ? saved.filter((x) => typeof x === "string") : [];
    } catch {
      return [];
    }
  });
  function toggle(step: string) {
    const next = done.includes(step) ? done.filter((x) => x !== step) : [...done, step];
    setDone(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      // Private window: the tick still shows until the page is left.
    }
  }
  return { done, toggle };
}

const weeksText = (weeks: number) =>
  weeks === 0 ? "this week" : `in ${weeks} ${weeks === 1 ? "week" : "weeks"}`;

function Step({
  step,
  ticked,
  estimate,
  onTick,
}: {
  step: RunwayStepOut;
  ticked: boolean;
  estimate: boolean;
  onTick: () => void;
}) {
  const id = `runway-${step.key}`;
  return (
    <li className="flex gap-2">
      <input id={id} type="checkbox" checked={ticked} onChange={onTick} className="mt-1" />
      <div className="flex flex-col">
        <label htmlFor={id} className="font-medium">
          {step.title}
        </label>
        <span className="text-small text-muted">
          {step.why}
          {estimate && " Estimate."}
        </span>
        <Link to={step.path} className="text-small text-primary underline">
          Open
          <span className="sr-only"> for {step.title}</span>
        </Link>
      </div>
    </li>
  );
}

/** Weeks left on this contract and what to do in each stretch before it ends. */
export function RunwaySection({ contractId }: { contractId: string }) {
  const runway = useGetContractRunway(contractId);
  const { done, toggle } = useDone(contractId);
  if (runway.isPending) return <div aria-hidden="true" className="h-16 rounded-card bg-soft" />;
  if (runway.isError) {
    return (
      <LoadError what="The runway" error={runway.error} onRetry={() => void runway.refetch()} />
    );
  }
  const r = runway.data;
  const heading = (
    <h2 id="runway-heading" className="text-h2 font-semibold">
      Runway
    </h2>
  );
  const box = "flex flex-col gap-3 rounded-2xl border border-line p-4";
  if (r.state !== "running" || r.weeks_left === null || r.end_date === null) {
    return (
      <section aria-labelledby="runway-heading" className={box}>
        {heading}
        <p>
          {r.state === "no_end_date"
            ? `What is the end date of this contract? ${r.note ?? ""} Use "Extend the contract" below to write it down.`
            : r.note}
        </p>
      </section>
    );
  }
  const now = r.steps.filter((s) => s.when === "now");
  const other = r.steps.filter((s) => s.when !== "now");
  const item = (s: RunwayStepOut) => (
    <Step
      key={s.key}
      step={s}
      ticked={done.includes(s.key)}
      estimate={r.estimates.includes(s.key)}
      onTick={() => toggle(s.key)}
    />
  );
  return (
    <section aria-labelledby="runway-heading" className={box}>
      {heading}
      <p>
        About {r.weeks_left} {r.weeks_left === 1 ? "week" : "weeks"} left, until{" "}
        {dateText(r.end_date)}.{" "}
        {now.length > 0 ? `This week: ${now.length} ${now.length === 1 ? "step" : "steps"}.` : ""}
      </p>
      {now.length > 0 ? (
        <ul aria-label="This week" className="flex flex-col gap-3">
          {now.map(item)}
        </ul>
      ) : (
        <p className="text-muted">
          Nothing to do this week. The plan starts at {SHOW_FROM_WEEKS} weeks before the end.
        </p>
      )}
      {other.length > 0 && (
        <details>
          <summary className="cursor-pointer font-medium">The whole plan</summary>
          <ul className="mt-2 flex flex-col gap-3">
            {other.map((s) => (
              <div key={s.key} className="flex flex-col gap-1">
                <span className="text-small text-muted">
                  {s.when === "later"
                    ? `Starts ${weeksText(Math.max(r.weeks_left! - s.from_weeks, 0))}`
                    : "Earlier"}
                </span>
                {item(s)}
              </div>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/** One calm line for Today, only when a running contract ends within 8 weeks. */
export function RunwayLine() {
  const contracts = useListContracts();
  const soon = (contracts.data?.items ?? []).find((c) => {
    if (!c.end_date || (c.status !== "active" && c.status !== "extended")) return false;
    const days = (Date.parse(c.end_date) - Date.parse(todayUtc())) / 864e5;
    return days >= 0 && days <= SHOW_FROM_WEEKS * 7;
  });
  return soon ? <RunwayLineFor id={soon.id} /> : null;
}

function RunwayLineFor({ id }: { id: string }) {
  const runway = useGetContractRunway(id);
  const { done } = useDone(id);
  const r = runway.data;
  if (r?.state !== "running" || r.weeks_left === null) return null;
  const left = r.steps.filter((s) => s.when === "now" && !done.includes(s.key)).length;
  return (
    <p>
      <Link to={`/money/contracts/${id}`} className="text-primary underline">
        Contract ends in {r.weeks_left} {r.weeks_left === 1 ? "week" : "weeks"}
      </Link>
      {` · this week: ${left} ${left === 1 ? "step" : "steps"}`}
    </p>
  );
}

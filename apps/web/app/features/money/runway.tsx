import { type RunwayStepOut, useGetContractRunway, useListContracts } from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { type BlockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { dateText, todayUtc } from "./words";

const SHOW_FROM_WEEKS = 8;

/** The steps the person ticked, kept in this browser only: the plan itself stores nothing.
 * shortcut: done marks in localStorage, move to the server when users ask. */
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
  label,
  onTick,
}: {
  step: RunwayStepOut;
  ticked: boolean;
  label?: string;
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
        {label && <span className="text-small text-muted">{label}</span>}
        <span className="text-small text-muted">{step.why}</span>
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
  const weeks = r.weeks_left;
  const days = r.days_left ?? 0;
  const now = r.steps.filter((s) => s.when === "now");
  const other = r.steps.filter((s) => s.when !== "now");
  const item = (s: RunwayStepOut) => {
    const label =
      s.when === "later"
        ? `Starts ${weeksText(Math.max(weeks - s.from_weeks, 0))}`
        : s.when === "earlier"
          ? "Earlier"
          : undefined;
    return (
      <Step
        key={s.key}
        step={s}
        ticked={done.includes(s.key)}
        label={label}
        onTick={() => toggle(s.key)}
      />
    );
  };
  return (
    <section aria-labelledby="runway-heading" className={box}>
      {heading}
      <p>
        {days} {days === 1 ? "day" : "days"} left, until {dateText(r.end_date)}.{" "}
        {now.length > 0 ? `This week: ${now.length} ${now.length === 1 ? "step" : "steps"}.` : ""}
      </p>
      <p className="text-small text-muted">
        A suggested order, not a rule. Skip what does not fit.
      </p>
      {now.length > 0 ? (
        <ul aria-label="This week" className="flex flex-col gap-3">
          {now.map(item)}
        </ul>
      ) : (
        <p className="text-muted">
          Nothing to do this week. The plan starts {SHOW_FROM_WEEKS} weeks before the end.
        </p>
      )}
      {other.length > 0 && (
        <details>
          <summary className="cursor-pointer font-medium">The whole plan</summary>
          <ul className="mt-2 flex flex-col gap-3">{other.map(item)}</ul>
        </details>
      )}
    </section>
  );
}

/** What Today shows: the contract ending within 8 weeks and its steps left this week. */
export function useRunwayLine() {
  const contracts = useListContracts();
  const soon = (contracts.data?.items ?? []).find((c) => {
    if (!c.end_date || (c.status !== "active" && c.status !== "extended")) return false;
    const days = (Date.parse(c.end_date) - Date.parse(todayUtc())) / 864e5;
    return days >= 0 && days <= SHOW_FROM_WEEKS * 7;
  });
  const id = soon?.id ?? "";
  const runway = useGetContractRunway(id, { query: { enabled: id !== "" } });
  const { done } = useDone(id);
  const r = runway.data;
  const status: BlockStatus = contracts.isPending
    ? "loading"
    : contracts.isError
      ? "error"
      : id === "" || r?.state === "running"
        ? id === ""
          ? "empty"
          : "ready"
        : runway.isPending || runway.isError
          ? "loading"
          : "empty";
  const left = r ? r.steps.filter((s) => s.when === "now" && !done.includes(s.key)).length : 0;
  return { id, days: r?.days_left ?? 0, left, status };
}

/** One calm line for Today, only when a running contract ends within 8 weeks. */
export function RunwayLine() {
  const { id, days, left, status } = useRunwayLine();
  if (status !== "ready") return null;
  return (
    <p>
      <Link to={`/money/contracts/${id}`} className="text-primary underline">
        Contract ends in {days} {days === 1 ? "day" : "days"}
      </Link>
      {` · this week: ${left} ${left === 1 ? "step" : "steps"}`}
    </p>
  );
}

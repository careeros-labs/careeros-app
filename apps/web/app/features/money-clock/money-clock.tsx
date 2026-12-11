import {
  type MoneyClockIn,
  type MoneyClockOut,
  getGetMoneyClockQueryKey,
  useGetMoneyClock,
  usePutMoneyClock,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";

const RANGES = [
  { value: "lt1", label: "Under 1 month" },
  { value: "1to3", label: "1 to 3 months" },
  { value: "3to6", label: "3 to 6 months" },
  { value: "6plus", label: "6 months or more" },
] as const;

const MODES = [
  { value: "range", label: "A range" },
  { value: "exact", label: "Exact numbers" },
  { value: "off", label: "Off" },
] as const;

function useSaveMoneyClock() {
  const queryClient = useQueryClient();
  return usePutMoneyClock({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetMoneyClockQueryKey(), saved),
    },
  });
}

function Form({ clock }: { clock: MoneyClockOut }) {
  const save = useSaveMoneyClock();
  const [mode, setMode] = useState<MoneyClockIn["mode"]>(clock.mode);
  const [savings, setSavings] = useState(clock.savings?.toString() ?? "");
  const [spend, setSpend] = useState(clock.monthly_spend?.toString() ?? "");
  const send = (data: MoneyClockIn) => save.mutate({ data });
  const exactOk = Number(savings) >= 0 && savings !== "" && Number(spend) > 0;

  return (
    <div className="mt-3 flex flex-col gap-3">
      <p className="text-muted">{clock.note}</p>
      <fieldset className="flex flex-wrap gap-2">
        <legend className="mb-1">How do you want to track it?</legend>
        {MODES.map((m) => (
          <label
            key={m.value}
            className="flex min-h-11 items-center gap-2 rounded-full border border-line-strong bg-surface px-3"
          >
            <input
              type="radio"
              name="money-mode"
              checked={mode === m.value}
              onChange={() => {
                setMode(m.value);
                if (m.value === "off") send({ mode: "off" });
              }}
            />
            {m.label}
          </label>
        ))}
      </fieldset>
      {mode === "off" && <p>Nothing is kept or shown. Your numbers were cleared.</p>}
      {mode === "range" && (
        <label className="flex flex-col gap-1">
          How long could your money last?
          <select
            value={clock.range ?? ""}
            onChange={(e) =>
              send({ mode: "range", range: e.target.value as MoneyClockIn["range"] })
            }
            className="min-h-11 w-fit rounded-full border border-line-strong bg-surface px-3"
          >
            <option value="" disabled>
              Pick one
            </option>
            {RANGES.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {mode === "exact" && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            send({ mode: "exact", savings: Number(savings), monthly_spend: Number(spend) });
          }}
        >
          <label className="flex flex-col gap-1">
            Savings
            <input
              type="number"
              min={0}
              value={savings}
              onChange={(e) => setSavings(e.target.value)}
              className="min-h-11 w-48 rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          <label className="flex flex-col gap-1">
            Spend each month
            <input
              type="number"
              min={1}
              value={spend}
              onChange={(e) => setSpend(e.target.value)}
              className="min-h-11 w-48 rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          <div>
            <PrimaryButton type="submit" busy={save.isPending} disabled={!exactOk}>
              Save numbers
            </PrimaryButton>
          </div>
        </form>
      )}
      {mode === "exact" && clock.runway_months != null && (
        <p>About {clock.runway_months} months of money (your estimate).</p>
      )}
      {save.isError && <p role="alert">It could not be saved. Try again.</p>}
    </div>
  );
}

/** Optional and private, closed until the person opens it. Self-contained: it can move. */
export function MoneyClockSection() {
  const clock = useGetMoneyClock();
  return (
    <details id="money-clock" className="mt-10 rounded-card border border-line bg-surface p-4">
      <summary className="min-h-11 cursor-pointer font-semibold">
        Money clock <span className="font-normal text-muted">(optional, private)</span>
      </summary>
      {clock.data ? <Form clock={clock.data} /> : <p className="mt-3">Loading…</p>}
    </details>
  );
}

/** One line on Today, only when the runway or a legal clock is shorter than a typical search. */
export function MoneyClockLine() {
  const clock = useGetMoneyClock().data;
  if (!clock?.deadline_offer) return null;
  const legal = clock.deadline_reason === "legal";
  return (
    <p>
      <Link
        to={legal ? "/me/status" : "/me#money-clock"}
        className="font-medium text-primary underline"
      >
        {legal
          ? "Your work-status clock is shorter than a typical job search"
          : "Your money may run out before a typical search ends"}
      </Link>
      {!legal && <span className="text-muted"> · your estimate</span>}
    </p>
  );
}

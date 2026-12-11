import {
  ApiError,
  type AssumptionOutLabel,
  type Equivalent,
  type PayOut,
  type RateAssumptions,
  type RateConvertIn,
  type RateConvertOut,
  type TaxTermsFact,
  useConvertRate,
} from "@careeros/api-client";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../components/button";
import { rateFamily } from "./rates";
import { SafeLink } from "./safe-link";
import { ScrollBox } from "../components/scroll-box";

export type From = RateConvertIn["from_tax_type"];
type Edits = Record<string, string>;

export const FROM_LABELS: Record<From, string> = {
  c2c: "C2C per hour",
  "1099": "1099 per hour",
  w2: "W2 per hour",
  salary: "Salary per year",
};
export const TYPE_WORDS: Record<From, string> = {
  c2c: "C2C",
  "1099": "1099",
  w2: "W2",
  salary: "Salary",
};
export const TYPES = Object.keys(FROM_LABELS).filter((t): t is From => t in FROM_LABELS);
const LABEL_WORDS: Record<AssumptionOutLabel, string> = {
  fact: "Fact",
  guess: "Guess",
  company_claim: "Company claim",
};
// Record<...> makes the compiler fail when the API adds an assumption we have no words for.
const EDITABLE: Record<keyof RateAssumptions, string> = {
  hours_per_week: "Hours a week",
  holidays: "Paid holidays a year",
  vacation: "Vacation days a year",
  sick_used: "Sick days used a year",
  business_costs: "Business costs a year in $ (insurance, accountant)",
  net_days: "Days until an invoice is paid",
  interest_rate: "Interest on money you wait for (0.04 = 4%)",
  employer_health: "Health cover an employer pays a year, in $",
  match_pct: "Salary job's 401(k) match (0.04 = 4%)",
  w2_health_value: "Health cover a W2 contract gives a year, in $",
  w2_match_pct: "W2 contract's 401(k) match (0.04 = 4%)",
};
const WORDS: Record<string, string> = {
  ...EDITABLE,
  ss_wage_base: "Social Security wage base, in $",
  se_share: "Share of profit that pays self-employment tax",
  ss_rate: "Social Security tax rate",
  medicare_rate: "Medicare tax rate",
};

export const hourly = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  trailingZeroDisplay: "stripIfInteger",
});
export const yearly = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

function amountText(e: Equivalent): string {
  if (e.amount === null) return e.note ?? "No match";
  // Display only: the maths is done by the API in decimals.
  return e.period === "year"
    ? `${yearly.format(Number(e.amount))}/yr`
    : `${hourly.format(Number(e.amount))}/hr`;
}

/** The job's pay as a starting point, or nothing when it is not plain US dollars per hour or year. */
export function payToCompare(pay: PayOut | null, terms: TaxTermsFact) {
  const first = pay?.min ?? pay?.max;
  if (!first || first.currency !== "USD") return undefined;
  if (first.period === "year") return { amount: first.amount, from: "salary" as const };
  return first.period === "hour"
    ? { amount: first.amount, from: rateFamily(terms) ?? "c2c" }
    : undefined;
}

/** "Field name → message" from a validation_failed answer. */
function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.code !== "validation_failed") return {};
  // The validation_failed details shape from the API's error list.
  const { fields = [] } = (error.details ?? {}) as { fields?: { loc: string[]; msg: string }[] };
  return Object.fromEntries(fields.map((f) => [f.loc.at(-1) ?? "", f.msg]));
}

function CasesTable({ result }: { result: RateConvertOut }) {
  const columns = TYPES.filter((t) => t !== result.from_tax_type);
  const per = result.from_tax_type === "salary" ? "/yr" : "/hr";
  return (
    <ScrollBox label="What this pay is worth as other pay">
      <table className="w-full text-left text-small">
        <caption className="pb-2 text-left font-medium">
          What ${result.amount}
          {per} {TYPE_WORDS[result.from_tax_type]} is worth as other pay
        </caption>
        <thead>
          <tr className="border-b border-line">
            <th scope="col" className="py-1 pr-3">
              Bench weeks
            </th>
            <th scope="col" className="py-1 pr-3">
              Paid hours
            </th>
            {columns.map((t) => (
              <th key={t} scope="col" className="py-1 pr-3">
                {TYPE_WORDS[t]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.cases.map((c) => (
            <tr key={c.bench_weeks} className="border-b border-line align-top">
              <th scope="row" className="py-1 pr-3">
                {c.bench_weeks}
              </th>
              <td className="py-1 pr-3">{Number(c.paid_hours).toLocaleString("en-US")}</td>
              {columns.map((t) => {
                const e = c.equivalents.find((x) => x.tax_type === t);
                return (
                  <td key={t} className="py-1 pr-3">
                    {e ? amountText(e) : "–"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollBox>
  );
}

function Assumptions({ result }: { result: RateConvertOut }) {
  return (
    <ul aria-label="What this is based on" className="flex flex-col gap-1 text-small text-muted">
      {result.assumptions.map((a) => (
        <li key={a.name}>
          {WORDS[a.name] ?? a.name}: {a.value} · {LABEL_WORDS[a.label]}
          {a.source_url && (
            <>
              {" · "}
              <SafeLink href={a.source_url}>Source</SafeLink>
              {a.checked_on && `, checked ${a.checked_on}`}
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

export const box = "min-h-11 rounded-xl border border-line-strong bg-surface px-3";

/** "Compare pay": one amount in, what it is worth as C2C, 1099, W2 and salary for 0, 4 and 8 bench weeks. */
export function ComparePay({ initial }: { initial?: { amount: string; from: From } }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [amount, setAmount] = useState(initial?.amount ?? "");
  const [from, setFrom] = useState<From>(initial?.from ?? "c2c");
  const [edits, setEdits] = useState<Edits>({});
  const [noAmount, setNoAmount] = useState(false);
  const convert = useConvertRate();
  const errors = fieldErrors(convert.error);
  const defaults = new Map(convert.data?.assumptions.map((a) => [a.name, a.value]));

  function send() {
    setNoAmount(!(Number(amount) > 0));
    if (Number(amount) > 0)
      convert.mutate({ data: { amount, from_tax_type: from, assumptions: edits } });
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    send();
  }
  const amountError = noAmount ? "Enter an amount above 0." : errors.amount;

  return (
    <>
      <SecondaryButton
        onClick={() => {
          ref.current?.showModal();
          if (amount && !convert.data) send();
        }}
      >
        Compare pay
      </SecondaryButton>
      <dialog
        ref={ref}
        aria-labelledby={`${id}-title`}
        className="mx-auto mt-[8vh] max-h-[84vh] w-[min(44rem,calc(100%-2rem))] overflow-y-auto rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-soft/80"
      >
        <div className="flex flex-col gap-4 p-5">
          <div className="flex items-start justify-between gap-3">
            <h2 id={`${id}-title`} className="text-h2 font-semibold">
              Compare pay
            </h2>
            <SecondaryButton onClick={() => ref.current?.close()}>Close</SecondaryButton>
          </div>
          <p className="text-small text-muted">
            Bench weeks are unpaid weeks between two contracts. A contractor is paid only for hours
            worked, so we show 0, 4 and 8 bench weeks a year: a range, not one number. Not tax
            advice: an estimate to compare offers.
          </p>
          <form noValidate onSubmit={submit} className="flex flex-col gap-3">
            <div className="flex flex-wrap items-end gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-amount`} className="text-small font-medium">
                  Amount
                </label>
                <input
                  id={`${id}-amount`}
                  type="number"
                  inputMode="decimal"
                  min="0"
                  step="any"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  aria-invalid={amountError ? true : undefined}
                  aria-describedby={amountError ? `${id}-amount-error` : undefined}
                  className={box}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-from`} className="text-small font-medium">
                  Pay type
                </label>
                <select
                  id={`${id}-from`}
                  value={from}
                  onChange={(e) => setFrom(TYPES.find((t) => t === e.target.value) ?? "c2c")}
                  className={box}
                >
                  {Object.entries(FROM_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
              <PrimaryButton type="submit" disabled={convert.isPending}>
                Compare
              </PrimaryButton>
            </div>
            {amountError && (
              <p id={`${id}-amount-error`} className="text-small text-danger">
                {amountError}
              </p>
            )}
            <details open={Object.keys(errors).length > 0 || undefined}>
              <summary className="cursor-pointer text-small font-medium text-primary">
                Change the assumptions
              </summary>
              <div className="mt-2 grid gap-3 sm:grid-cols-2">
                {Object.entries(EDITABLE).map(([name, label]) => (
                  <div key={name} className="flex flex-col gap-1">
                    <label htmlFor={`${id}-${name}`} className="text-small font-medium">
                      {label}
                    </label>
                    <input
                      id={`${id}-${name}`}
                      type="number"
                      inputMode="decimal"
                      step="any"
                      min="0"
                      placeholder={defaults.get(name)}
                      value={edits[name] ?? ""}
                      onChange={(e) => {
                        const next = { ...edits, [name]: e.target.value };
                        if (!e.target.value) delete next[name];
                        setEdits(next);
                      }}
                      aria-invalid={errors[name] ? true : undefined}
                      aria-describedby={errors[name] ? `${id}-${name}-error` : undefined}
                      className={box}
                    />
                    {errors[name] && (
                      <p id={`${id}-${name}-error`} className="text-small text-danger">
                        {errors[name]}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </details>
          </form>
          {convert.isError && Object.keys(errors).length === 0 && (
            <p role="alert">Could not compare. Try again.</p>
          )}
          {convert.data && (
            <>
              <CasesTable result={convert.data} />
              <Assumptions result={convert.data} />
              <p className="text-small">{convert.data.note}</p>
            </>
          )}
        </div>
      </dialog>
    </>
  );
}

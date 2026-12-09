import { convertRate } from "@careeros/api-client";
import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../components/button";
import { FROM_LABELS, type From, TYPES, TYPE_WORDS, box, hourly, yearly } from "./compare-pay";
import { catchUpMonth, choiceOutcome, runwayMonths } from "./runway";

export type OfferText = { amount: string; from: From; start: string };
type Offer = { name: string; amount: string; from: From; startMonth: number };
type Checked = { savings: number; monthlyCosts: number; months: number; offers: Offer[] };

// The rate converter answers for these bench weeks; 4 is the middle case, as offers use.
const BENCH_WEEKS = ["0", "4", "8"];

const NAMES = ["Offer A", "Offer B"];
const months = (n: number) => `${n} month${n === 1 ? "" : "s"}`;
const number = (text: string) => (text.trim() === "" ? Number.NaN : Number(text));
const wholeMonths = (n: number) => Number.isInteger(n) && n >= 0 && n <= 120;

/** The typed numbers, or the first one that is missing or wrong, in plain words. */
function check(savings: string, costs: string, horizon: string, offers: OfferText[]) {
  const [s, c, h] = [savings, costs, horizon].map(number) as [number, number, number];
  if (!(s >= 0)) return "Enter your savings: $0 or more.";
  if (!(c >= 0)) return "Enter your costs a month: $0 or more.";
  if (!wholeMonths(h) || h < 1) return "Months to compare: a whole number from 1 to 120.";
  const checked: Offer[] = [];
  for (const [i, o] of offers.entries()) {
    const name = NAMES[i] ?? "";
    if (!(number(o.amount) > 0)) return `Enter ${name}'s pay: more than $0.`;
    const start = number(o.start);
    if (!wholeMonths(start)) return `${name}'s start: a whole number of months from 0 to 120.`;
    checked.push({ name, amount: o.amount.trim(), from: o.from, startMonth: start });
  }
  return { savings: s, monthlyCosts: c, months: h, offers: checked } satisfies Checked;
}

/** What one offer is worth a year in salary dollars: the rate converter's answer for those bench weeks. */
async function worth(offer: Offer, benchWeeks: number): Promise<number> {
  const answer = await convertRate({
    amount: offer.amount,
    from_tax_type: offer.from,
    assumptions: {},
  });
  const match = answer.cases.find((c) => c.bench_weeks === benchWeeks);
  if (!match) throw new Error("The rate converter gave no answer for these bench weeks.");
  return Number(match.yearly_value);
}

function payText({ amount, from }: Offer) {
  return from === "salary"
    ? `${yearly.format(Number(amount))} a year salary`
    : `${hourly.format(Number(amount))}/hr ${TYPE_WORDS[from]}`;
}

function OfferFields({
  name,
  value,
  onChange,
}: {
  name: string;
  value: OfferText;
  onChange: (next: OfferText) => void;
}) {
  const id = useId();
  return (
    <fieldset className="flex flex-wrap items-end gap-3 rounded-xl border border-line p-3">
      <legend className="px-1 text-small font-semibold">{name}</legend>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-amount`} className="text-small font-medium">
          Pay
        </label>
        <input
          id={`${id}-amount`}
          type="number"
          inputMode="decimal"
          min="0"
          step="any"
          value={value.amount}
          onChange={(e) => onChange({ ...value, amount: e.target.value })}
          className={box}
        />
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-from`} className="text-small font-medium">
          Pay type
        </label>
        <select
          id={`${id}-from`}
          value={value.from}
          onChange={(e) =>
            onChange({ ...value, from: TYPES.find((t) => t === e.target.value) ?? "c2c" })
          }
          className={box}
        >
          {Object.entries(FROM_LABELS).map(([type, label]) => (
            <option key={type} value={type}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-start`} className="text-small font-medium">
          Pay starts in (months)
        </label>
        <input
          id={`${id}-start`}
          type="number"
          inputMode="numeric"
          min="0"
          max="120"
          step="1"
          value={value.start}
          onChange={(e) => onChange({ ...value, start: e.target.value })}
          className={box}
        />
      </div>
    </fieldset>
  );
}

function Results({ input, values }: { input: Checked; values: number[] }) {
  const id = useId();
  const runway = runwayMonths(input.savings, input.monthlyCosts);
  const choices = input.offers.map((o, i) => ({
    yearlyValue: values[i] ?? 0,
    startMonth: o.startMonth,
  }));
  const outcomes = choices.map((c) => choiceOutcome(c, input));
  const [a, b] = outcomes;
  const difference = (a?.total ?? 0) - (b?.total ?? 0);
  const catchUp = choices[0] && choices[1] ? catchUpMonth(choices[0], choices[1]) : null;
  const later =
    (choices[1]?.startMonth ?? 0) >= (choices[0]?.startMonth ?? 0) ? NAMES[1] : NAMES[0];
  return (
    <div className="flex flex-col gap-3" aria-live="polite">
      <p className="font-medium">
        {runway === null
          ? "With no monthly costs, waiting uses none of your savings."
          : `With ${yearly.format(input.savings)} saved and ${yearly.format(input.monthlyCosts)} spent a month, you have ${months(runway)}.`}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {input.offers.map((offer, i) => {
          const result = outcomes[i];
          if (!result) return null;
          const headingId = `${id}-${i}`;
          return (
            <section
              key={offer.name}
              aria-labelledby={headingId}
              className="flex flex-col gap-1 rounded-xl border border-line p-3 text-small"
            >
              <h3 id={headingId} className="font-semibold">
                {offer.name}
              </h3>
              <p>
                {payText(offer)}, worth about {yearly.format(values[i] ?? 0)} a year as a salary.
              </p>
              <p>
                {offer.startMonth === 0
                  ? "Pay starts now."
                  : `Pay starts in ${months(offer.startMonth)}.`}
              </p>
              <p className="font-medium">
                Adds about {yearly.format(result.total)} over {months(input.months)}.
              </p>
              {result.runsOut ? (
                <p className="text-danger">
                  Your savings run out after {months(runway ?? 0)}, before this pay starts.
                </p>
              ) : (
                <p>
                  Savings used before pay starts: {yearly.format(result.savingsUsed)}
                  {result.savingsUsed > 0 && ` (${yearly.format(result.savingsLeft)} left)`}.
                </p>
              )}
            </section>
          );
        })}
      </div>
      <p className="font-medium">
        {difference === 0
          ? `Over ${months(input.months)}, both bring about the same.`
          : `Over ${months(input.months)}, ${difference > 0 ? NAMES[0] : NAMES[1]} brings about ${yearly.format(Math.abs(difference))} more.`}
        {catchUp !== null &&
          ` ${later} draws level by month ${catchUp}, if its work lasts that long.`}
      </p>
    </div>
  );
}

/**
 * "Take now or wait?": savings ÷ monthly costs as months of runway, and what two offers bring over
 * the next months. Each offer's yearly worth comes from the rate converter (one set of rules);
 * savings and costs stay in the browser. Pass `initial` to open it with an offer's numbers.
 */
export function WaitOrTake({
  initial,
  buttonText = "Take now or wait?",
}: {
  initial?: [OfferText, OfferText];
  buttonText?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [savings, setSavings] = useState("");
  const [costs, setCosts] = useState("");
  const [horizon, setHorizon] = useState("12");
  const [bench, setBench] = useState("4");
  const [offers, setOffers] = useState<OfferText[]>(
    initial ?? [
      { amount: "", from: "c2c", start: "0" },
      { amount: "", from: "c2c", start: "2" },
    ],
  );
  const [problem, setProblem] = useState<string | null>(null);
  const run = useMutation({
    mutationFn: async ({ input, benchWeeks }: { input: Checked; benchWeeks: number }) =>
      Promise.all(input.offers.map((offer) => worth(offer, benchWeeks))),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const checked = check(savings, costs, horizon, offers);
    setProblem(typeof checked === "string" ? checked : null);
    if (typeof checked !== "string") run.mutate({ input: checked, benchWeeks: Number(bench) });
  }

  const field = (label: string, value: string, set: (v: string) => void, name: string) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={`${id}-${name}`} className="text-small font-medium">
        {label}
      </label>
      <input
        id={`${id}-${name}`}
        type="number"
        inputMode="decimal"
        min="0"
        step="any"
        value={value}
        onChange={(e) => set(e.target.value)}
        className={box}
      />
    </div>
  );

  return (
    <>
      <SecondaryButton onClick={() => ref.current?.showModal()}>{buttonText}</SecondaryButton>
      <dialog
        ref={ref}
        aria-labelledby={`${id}-title`}
        className="mx-auto mt-[8vh] max-h-[84vh] w-[min(44rem,calc(100%-2rem))] overflow-y-auto rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-ink/40"
      >
        <div className="flex flex-col gap-4 p-5">
          <div className="flex items-start justify-between gap-3">
            <h2 id={`${id}-title`} className="text-h2 font-semibold">
              Take now or wait?
            </h2>
            <SecondaryButton onClick={() => ref.current?.close()}>Close</SecondaryButton>
          </div>
          <p className="text-small text-muted">
            Runway is how many months your savings pay your costs with no pay coming in. Compare
            taking one offer now with waiting for a better one, in dollars.
          </p>
          <form noValidate onSubmit={submit} className="flex flex-col gap-3">
            <div className="flex flex-wrap items-end gap-3">
              {field("Savings, in $", savings, setSavings, "savings")}
              {field("Costs a month, in $", costs, setCosts, "costs")}
              {field("Months to compare", horizon, setHorizon, "months")}
              <div className="flex flex-col gap-1">
                <label htmlFor={`${id}-bench`} className="text-small font-medium">
                  Bench weeks a year
                </label>
                <select
                  id={`${id}-bench`}
                  value={bench}
                  onChange={(e) => setBench(e.target.value)}
                  className={box}
                >
                  {BENCH_WEEKS.map((weeks) => (
                    <option key={weeks} value={weeks}>
                      {weeks}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {offers.map((offer, i) => (
              <OfferFields
                key={NAMES[i]}
                name={NAMES[i] ?? ""}
                value={offer}
                onChange={(next) => setOffers(offers.map((o, j) => (j === i ? next : o)))}
              />
            ))}
            <div>
              <PrimaryButton type="submit" disabled={run.isPending}>
                Compare
              </PrimaryButton>
            </div>
            {problem && (
              <p role="alert" className="text-small text-danger">
                {problem}
              </p>
            )}
          </form>
          {run.isError && !problem && (
            <p role="alert">Could not compare. Check the pay amounts and try again.</p>
          )}
          {run.data && run.variables && !problem && (
            <Results input={run.variables.input} values={run.data} />
          )}
          <p className="text-small text-muted">
            Worth is the salary that would leave you in the same place, before income tax, from
            Compare pay's default assumptions; it assumes {run.variables?.benchWeeks ?? bench}{" "}
            unpaid bench weeks a year (weeks with no contract between two contracts). Savings and
            costs are worked out in this browser and not saved. A rough estimate, not tax advice.
          </p>
        </div>
      </dialog>
    </>
  );
}

import type { Money, PayOut, RateFloorOutput, TaxTermsFact } from "@careeros/api-client";

// A rule of thumb, not tax maths: C2C or 1099 pay is about 15–25% above W2 pay for the same work
// (C2C = W2 × (1 + p)), because the contractor pays the employer's taxes and has no benefits.
// The user can change the range.
export type Gap = { min: number; max: number };
export const DEFAULT_GAP: Gap = { min: 15, max: 25 };
const HOURS_A_YEAR = 2080;

export type RateFamily = "c2c" | "1099" | "w2";
const FAMILY_WORDS: Record<RateFamily, string> = { c2c: "C2C", "1099": "1099", w2: "W2" };
const FAMILY_OF: Partial<Record<string, RateFamily>> = {
  c2c: "c2c",
  corp_to_corp_ok: "c2c",
  "1099": "1099",
  w2: "w2",
  w2_only: "w2",
};

/** A decimal string as whole cents (half up), using only whole numbers; null when it is not a plain amount. */
export function toCents(amount: string): number | null {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(amount.trim());
  if (!match) return null;
  const [, whole = "0", fraction = ""] = match;
  const cents = Number(whole) * 100 + Number(fraction.slice(0, 2).padEnd(2, "0"));
  return Number(fraction[2] ?? "0") >= 5 ? cents + 1 : cents;
}

export function wholeDollars(cents: number): number {
  return Math.floor((cents + 50) / 100);
}

export function yearlyCents(hourlyCents: number): number {
  return hourlyCents * HOURS_A_YEAR;
}

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  trailingZeroDisplay: "stripIfInteger",
});

/** "$65" or "$65.50", from cents, through a decimal string so no float is involved. */
export function formatCents(cents: number): string {
  const text = `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
  return money.format(text as Intl.StringNumericLiteral); // a plain decimal string built just above
}

/** One tax family for the job's pay; null when the job names none, or more than one. */
export function rateFamily(terms: TaxTermsFact): RateFamily | null {
  const families = new Set((terms.value ?? []).map((t) => FAMILY_OF[t]).filter((f) => f));
  return families.size === 1 ? ([...families][0] ?? null) : null;
}

function hourlyUsdCents(value: Money | null | undefined): number | null {
  return value && value.period === "hour" && value.currency === "USD"
    ? toCents(value.amount)
    : null;
}

/** The job's hourly USD pay as a cents range, when both ends (or the one end) are hourly. */
function hourlyRange(pay: PayOut | null): [number, number] | null {
  const low = hourlyUsdCents(pay?.min ?? pay?.max);
  const high = hourlyUsdCents(pay?.max ?? pay?.min);
  return low === null || high === null ? null : [low, high];
}

/** C2C or 1099 cents ÷ (1 + p), in whole cents rounded half up, with whole numbers only. */
export const toW2Cents = (cents: number, percent: number) =>
  Math.floor((cents * 200 + (100 + percent)) / (2 * (100 + percent)));

/** W2 cents × (1 + p), in whole cents rounded half up. */
export const toC2cCents = (cents: number, percent: number) =>
  Math.floor((cents * (100 + percent) + 50) / 100);

function dollarRange(low: number, high: number): string {
  const [a, b] = [wholeDollars(low), wholeDollars(high)];
  return a === b ? `$${a}` : `$${a}–${b}`;
}

/** "≈ $56–61/hr W2 (rule of thumb)" for hourly C2C or 1099 pay, the other way for W2; else null. */
export function estimateLine(pay: PayOut | null, terms: TaxTermsFact, gap: Gap): string | null {
  const range = hourlyRange(pay);
  const family = rateFamily(terms);
  if (!range || !family) return null;
  const [low, high] = range;
  const text =
    family === "w2"
      ? `${dollarRange(toC2cCents(low, gap.min), toC2cCents(high, gap.max))}/hr C2C`
      : `${dollarRange(toW2Cents(low, gap.max), toW2Cents(high, gap.min))}/hr W2`;
  return `≈ ${text} (rule of thumb)`;
}

/** How the pay compares with the user's floor for the same tax term, hourly only; else null. */
export function floorLine(
  pay: PayOut | null,
  terms: TaxTermsFact,
  floors: RateFloorOutput[],
): string | null {
  const range = hourlyRange(pay);
  const family = rateFamily(terms);
  const floor = floors.find((f) => f.tax_term === family && f.period === "hour");
  const floorCents = floor && floor.currency === "USD" ? toCents(floor.amount) : null;
  if (!range || !family || floorCents === null) return null;
  const name = `${formatCents(floorCents)} ${FAMILY_WORDS[family]} floor`;
  if (range[0] >= floorCents) return `Meets your ${name}`;
  if (range[1] < floorCents) return `Below your ${name}`;
  return `Your ${name} is inside this range`;
}

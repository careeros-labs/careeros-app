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

type CentsRange = { low: number | null; high: number | null };

/** The job's hourly USD pay in cents; a missing end stays null ("up to" or "from" pay). */
function hourlyRange(pay: PayOut | null): CentsRange | null {
  if (!pay || (!pay.min && !pay.max)) return null;
  const [low, high] = [pay.min, pay.max].map((end) => (end ? hourlyUsdCents(end) : null));
  if ((pay.min && low === null) || (pay.max && high === null)) return null;
  return { low: low ?? null, high: high ?? null };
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
  const toW2 = family !== "w2";
  const lowEnd = (cents: number) => (toW2 ? toW2Cents(cents, gap.max) : toC2cCents(cents, gap.min));
  const highEnd = (cents: number) =>
    toW2 ? toW2Cents(cents, gap.min) : toC2cCents(cents, gap.max);
  const { low, high } = range;
  const amount =
    low !== null && high !== null
      ? dollarRange(lowEnd(low), highEnd(high))
      : low !== null
        ? `from $${wholeDollars(lowEnd(low))}`
        : `up to $${wholeDollars(highEnd(high ?? 0))}`;
  return `≈ ${amount}/hr ${toW2 ? "W2" : "C2C"} (rule of thumb)`;
}

/**
 * How the pay compares with the user's floor for the same tax term and currency, hourly only; else
 * null. Pay below the floor by at most 10% is a near miss to check, not a no.
 */
export function floorLine(
  pay: PayOut | null,
  terms: TaxTermsFact,
  floors: RateFloorOutput[],
): string | null {
  const range = hourlyRange(pay);
  const family = rateFamily(terms);
  const floor = floors.find(
    (f) => f.tax_term === family && f.period === "hour" && f.currency === "USD",
  );
  const floorCents = floor ? toCents(floor.amount) : null;
  if (!range || !family || floorCents === null) return null;
  const name = `${formatCents(floorCents)} ${FAMILY_WORDS[family]} floor`;
  const { low, high } = range;
  if (low !== null && low >= floorCents) return `Meets your ${name}`;
  if (high !== null && high < floorCents) {
    return high * 10 >= floorCents * 9 ? `Check: close to your ${name}` : `Below your ${name}`;
  }
  return `Your ${name} is inside this range`;
}

/** The Money rate lens: the same pay as C2C or 1099 per hour, W2 per hour, or per year. */
export type Lens = "contract" | "w2" | "year";

const yearly = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

/**
 * One floor seen through a lens: "≈ $52–57/hr" and whether it is an estimate. Only the floor's own
 * family and period is exact; a C2C ↔ W2 move uses the gap range, and an hour ↔ year move assumes
 * 2,080 hours. "Per year" is a W2 salary, so a C2C or 1099 floor goes through W2 first (billing is
 * not a salary). Null when the amount is not plain USD by the hour or the year.
 */
export function throughLens(
  floor: RateFloorOutput,
  lens: Lens,
  gap: Gap,
): { text: string; estimate: boolean } | null {
  const cents = floor.currency === "USD" ? toCents(floor.amount) : null;
  if (cents === null || (floor.period !== "hour" && floor.period !== "year")) return null;
  const byYear = floor.period === "year";
  const hour = byYear ? Math.floor((cents + HOURS_A_YEAR / 2) / HOURS_A_YEAR) : cents;
  const contractor = floor.tax_term === "c2c" || floor.tax_term === "1099";
  if (lens === "year") {
    if (byYear && !contractor) {
      return { text: `${yearly.format(wholeDollars(cents))}/yr`, estimate: false };
    }
    const [low, high] = contractor
      ? [toW2Cents(hour, gap.max), toW2Cents(hour, gap.min)]
      : [hour, hour];
    // About a salary, so whole thousands: $108,160 → $108k.
    const k = (c: number) => Math.floor((wholeDollars(yearlyCents(c)) + 500) / 1000);
    const [a, b] = [k(low), k(high)];
    return { text: `≈ $${a === b ? a : `${a}k–${b}`}k/yr`, estimate: true };
  }
  if ((lens === "contract") === contractor) {
    const text = byYear ? `≈ $${wholeDollars(hour)}/hr` : `${formatCents(hour)}/hr`;
    return { text, estimate: byYear };
  }
  const [low, high] = contractor
    ? [toW2Cents(hour, gap.max), toW2Cents(hour, gap.min)]
    : [toC2cCents(hour, gap.min), toC2cCents(hour, gap.max)];
  return { text: `≈ ${dollarRange(low, high)}/hr`, estimate: true };
}

import { type Gap, estimateLine, toW2Cents } from "./rates";

const EXAMPLE_CENTS = 7000;
const dollars = (cents: number) =>
  `$${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
const step = (percent: number) =>
  `$70 ÷ 1.${String(percent).padStart(2, "0")} = ${dollars(toW2Cents(EXAMPLE_CENTS, percent))}`;

/** "$70 ÷ 1.25 = $56.00 and $70 ÷ 1.15 = $60.87, so $70/hr C2C ≈ $56–61/hr W2", from the user's range. */
export function rateExample(gap: Gap): string {
  const seventy = { amount: "70", currency: "USD", period: "hour" } as const;
  const line = estimateLine({ min: seventy, max: seventy, quote: null }, { value: ["c2c"] }, gap);
  const steps = gap.min === gap.max ? step(gap.max) : `${step(gap.max)} and ${step(gap.min)}`;
  return `${steps}, so $70/hr C2C ${line?.replace(" (rule of thumb)", "") ?? ""}`;
}

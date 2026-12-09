import { type Gap, estimateLine } from "./rates";

/** "$70/hr C2C ≈ $53–60/hr W2", the example both the job detail and Settings show. */
export function rateExample(gap: Gap): string {
  const line = estimateLine(
    { min: { amount: "70", currency: "USD", period: "hour" }, max: null, quote: null },
    { value: ["c2c"] },
    gap,
  );
  return `$70/hr C2C ${line?.replace(" (rule of thumb)", "") ?? ""}`;
}

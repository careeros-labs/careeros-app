import type { PayOut, RateFloorOutput, TaxTermsFact } from "@careeros/api-client";
import { describe, expect, it } from "vitest";

import {
  DEFAULT_GAP,
  estimateLine,
  floorLine,
  rateFamily,
  throughLens,
  toC2cCents,
  toCents,
  toW2Cents,
  wholeDollars,
  yearlyCents,
} from "./rates";

const hourly = (min: string | null, max: string | null = min): PayOut => ({
  min: min ? { amount: min, currency: "USD", period: "hour" } : null,
  max: max ? { amount: max, currency: "USD", period: "hour" } : null,
  quote: null,
});
const terms = (...value: NonNullable<TaxTermsFact["value"]>): TaxTermsFact => ({ value });
const floor = (
  tax_term: "c2c" | "w2" | "1099" | "full_time",
  amount: string,
  period: "hour" | "year" = "hour",
) => ({
  tax_term,
  amount,
  currency: "USD",
  period,
});

describe("money in cents", () => {
  it("reads decimal strings into whole cents without floats", () => {
    expect(toCents("70")).toBe(7000);
    expect(toCents("70.5")).toBe(7050);
    expect(toCents("70.505")).toBe(7051);
    expect(toCents("70.504")).toBe(7050);
    expect(toCents("0.1")).toBe(10);
    expect(toCents("abc")).toBeNull();
    expect(toCents("-5")).toBeNull();
  });

  it("rounds cents to whole dollars, half up", () => {
    expect(wholeDollars(5250)).toBe(53);
    expect(wholeDollars(5249)).toBe(52);
    expect(wholeDollars(5950)).toBe(60);
  });

  it("makes yearly pay from hourly with 2,080 hours", () => {
    expect(yearlyCents(7000)).toBe(14_560_000);
  });
});

describe("rateFamily", () => {
  it("knows one tax family, and nothing when the job mixes them or does not say", () => {
    expect(rateFamily(terms("c2c"))).toBe("c2c");
    expect(rateFamily(terms("corp_to_corp_ok"))).toBe("c2c");
    expect(rateFamily(terms("1099"))).toBe("1099");
    expect(rateFamily(terms("w2_only"))).toBe("w2");
    expect(rateFamily(terms("c2c", "w2"))).toBeNull();
    expect(rateFamily({ value: null })).toBeNull();
    expect(rateFamily(terms("no_c2c"))).toBeNull();
  });
});

describe("estimateLine", () => {
  // The book's rule: C2C = W2 × (1 + p), so W2 = C2C ÷ (1 + p).
  it("divides C2C and 1099 pay by 1 + p to guess W2 pay", () => {
    // $70 ÷ 1.25 = $56.00 and $70 ÷ 1.15 = $60.87
    expect(estimateLine(hourly("70"), terms("c2c"), DEFAULT_GAP)).toBe(
      "≈ $56–61/hr W2 (rule of thumb)",
    );
    // $70 ÷ 1.25 = $56.00 and $75 ÷ 1.15 = $65.22
    expect(estimateLine(hourly("70", "75"), terms("1099"), DEFAULT_GAP)).toBe(
      "≈ $56–65/hr W2 (rule of thumb)",
    );
  });

  it("multiplies W2 pay by 1 + p to guess C2C pay", () => {
    // $56 × 1.15 = $64.40 and $56 × 1.20 = $67.20
    expect(estimateLine(hourly("56"), terms("w2"), { min: 15, max: 20 })).toBe(
      "≈ $64–67/hr C2C (rule of thumb)",
    );
  });

  it("uses the edited range and shows one number when the range is one value", () => {
    // $100 ÷ 1.20 = $83.33
    expect(estimateLine(hourly("100"), terms("c2c"), { min: 20, max: 20 })).toBe(
      "≈ $83/hr W2 (rule of thumb)",
    );
  });

  it("works in whole cents, half up, before rounding to dollars", () => {
    expect(toW2Cents(7000, 25)).toBe(5600);
    expect(toW2Cents(7000, 15)).toBe(6087); // 6086.96
    expect(toW2Cents(3, 20)).toBe(3); // 2.5 rounds up
    expect(toC2cCents(5600, 15)).toBe(6440);
    expect(toC2cCents(5, 10)).toBe(6); // 5.5 rounds up
  });

  it("keeps 'up to' and 'from' when the job gives only one end of the pay", () => {
    // Up to $60 ÷ 1.15 = $52.17; from $60 ÷ 1.25 = $48.00
    expect(estimateLine(hourly(null, "60"), terms("c2c"), DEFAULT_GAP)).toBe(
      "≈ up to $52/hr W2 (rule of thumb)",
    );
    expect(estimateLine(hourly("60", null), terms("c2c"), DEFAULT_GAP)).toBe(
      "≈ from $48/hr W2 (rule of thumb)",
    );
    // Up to $50 × 1.25 = $62.50; from $50 × 1.15 = $57.50
    expect(estimateLine(hourly(null, "50"), terms("w2"), DEFAULT_GAP)).toBe(
      "≈ up to $63/hr C2C (rule of thumb)",
    );
    expect(estimateLine(hourly("50", null), terms("w2"), DEFAULT_GAP)).toBe(
      "≈ from $58/hr C2C (rule of thumb)",
    );
  });

  it("says nothing when one end is hourly and the other is not", () => {
    const mixed: PayOut = {
      min: { amount: "70", currency: "USD", period: "hour" },
      max: { amount: "145000", currency: "USD", period: "year" },
      quote: null,
    };
    expect(estimateLine(mixed, terms("c2c"), DEFAULT_GAP)).toBeNull();
  });

  it("says nothing for unknown or yearly pay, or an unknown tax term", () => {
    expect(estimateLine(null, terms("c2c"), DEFAULT_GAP)).toBeNull();
    expect(estimateLine(hourly(null), terms("c2c"), DEFAULT_GAP)).toBeNull();
    const yearly: PayOut = {
      min: { amount: "145000", currency: "USD", period: "year" },
      max: null,
      quote: null,
    };
    expect(estimateLine(yearly, terms("c2c"), DEFAULT_GAP)).toBeNull();
    expect(estimateLine(hourly("70"), { value: null }, DEFAULT_GAP)).toBeNull();
    expect(estimateLine(hourly("70"), terms("c2c", "w2"), DEFAULT_GAP)).toBeNull();
    const euros: PayOut = {
      min: { amount: "70", currency: "EUR", period: "hour" },
      max: null,
      quote: null,
    };
    expect(estimateLine(euros, terms("c2c"), DEFAULT_GAP)).toBeNull();
  });
});

describe("floorLine", () => {
  it("compares with the floor for the same tax term and period only", () => {
    expect(floorLine(hourly("70", "75"), terms("c2c"), [floor("c2c", "65")])).toBe(
      "Meets your $65 C2C floor",
    );
    expect(floorLine(hourly("50", "55"), terms("c2c"), [floor("c2c", "65")])).toBe(
      "Below your $65 C2C floor",
    );
    expect(floorLine(hourly("60", "70"), terms("c2c"), [floor("c2c", "65")])).toBe(
      "Your $65 C2C floor is inside this range",
    );
    expect(floorLine(hourly("65.50"), terms("c2c"), [floor("c2c", "65.50")])).toBe(
      "Meets your $65.50 C2C floor",
    );
  });

  it("never says 'Meets' for 'up to' pay, and never 'Below' for 'from' pay", () => {
    const c2c65 = [floor("c2c", "65")];
    expect(floorLine(hourly(null, "70"), terms("c2c"), c2c65)).toBe(
      "Your $65 C2C floor is inside this range",
    );
    expect(floorLine(hourly(null, "50"), terms("c2c"), c2c65)).toBe("Below your $65 C2C floor");
    expect(floorLine(hourly("70", null), terms("c2c"), c2c65)).toBe("Meets your $65 C2C floor");
    expect(floorLine(hourly("60", null), terms("c2c"), c2c65)).toBe(
      "Your $65 C2C floor is inside this range",
    );
    expect(floorLine(hourly("40", null), terms("c2c"), c2c65)).toBe(
      "Your $65 C2C floor is inside this range",
    );
  });

  it("says 'Check' when the pay is below the floor but within 10% of it", () => {
    const c2c65 = [floor("c2c", "65")];
    // 10% under $65 is $58.50.
    expect(floorLine(hourly("59", "60"), terms("c2c"), c2c65)).toBe(
      "Check: close to your $65 C2C floor",
    );
    expect(floorLine(hourly(null, "58.50"), terms("c2c"), c2c65)).toBe(
      "Check: close to your $65 C2C floor",
    );
    expect(floorLine(hourly("55", "58.49"), terms("c2c"), c2c65)).toBe("Below your $65 C2C floor");
  });

  it("picks the floor in the pay's currency, so another currency's floor does not hide it", () => {
    const floors = [{ ...floor("c2c", "5000"), currency: "INR" }, floor("c2c", "65")];
    expect(floorLine(hourly("70"), terms("c2c"), floors)).toBe("Meets your $65 C2C floor");
  });

  it("never compares across tax terms or periods", () => {
    expect(floorLine(hourly("70"), terms("c2c"), [floor("w2", "65")])).toBeNull();
    expect(floorLine(hourly("70"), terms("c2c"), [floor("c2c", "140000", "year")])).toBeNull();
    expect(floorLine(null, terms("c2c"), [floor("c2c", "65")])).toBeNull();
  });
});

describe("throughLens (the Money rate lens)", () => {
  it("keeps a floor exact in its own family and marks every conversion an estimate", () => {
    const c2c = floor("c2c", "65");
    expect(throughLens(c2c, "contract", DEFAULT_GAP)).toEqual({ text: "$65/hr", estimate: false });
    // $65 ÷ 1.25 = $52.00 and $65 ÷ 1.15 = $56.52 → $52–57
    expect(throughLens(c2c, "w2", DEFAULT_GAP)).toEqual({ text: "≈ $52–57/hr", estimate: true });
    // Per year means a W2 salary: $52–57 W2 × 2,080 hours ≈ $108k–118k, never $65 × 2,080 of billing.
    expect(throughLens(c2c, "year", DEFAULT_GAP)).toEqual({
      text: "≈ $108k–118k/yr",
      estimate: true,
    });
  });

  it("turns a W2 floor into a contract range and a salary into hours", () => {
    // $50 × 1.15 = $57.50 and $50 × 1.25 = $62.50 → $58–63 (half up)
    expect(throughLens(floor("w2", "50"), "contract", DEFAULT_GAP)).toEqual({
      text: "≈ $58–63/hr",
      estimate: true,
    });
    const salary = floor("full_time", "130000", "year");
    expect(throughLens(salary, "year", DEFAULT_GAP)).toEqual({
      text: "$130,000/yr",
      estimate: false,
    });
    // $130,000 ÷ 2,080 = $62.50 an hour
    expect(throughLens(salary, "w2", DEFAULT_GAP)).toEqual({ text: "≈ $63/hr", estimate: true });
    expect(throughLens(salary, "contract", DEFAULT_GAP)).toEqual({
      text: "≈ $72–78/hr",
      estimate: true,
    });
  });

  it("goes there and back: the yearly salary of a C2C floor turns back into that floor", () => {
    // $65 C2C → $52.00–56.52 W2 → $108,160–117,561.60 a year; each end back through the C2C lens.
    expect(throughLens(floor("full_time", "108160", "year"), "contract", DEFAULT_GAP)).toEqual({
      text: "≈ $60–65/hr",
      estimate: true,
    });
    expect(throughLens(floor("full_time", "117561.60", "year"), "contract", DEFAULT_GAP)).toEqual({
      text: "≈ $65–71/hr",
      estimate: true,
    });
    expect(throughLens(floor("w2", "50"), "year", DEFAULT_GAP)).toEqual({
      text: "≈ $104k/yr",
      estimate: true,
    });
  });

  it("says nothing for an amount it cannot read or another currency", () => {
    expect(throughLens(floor("c2c", "about 70"), "w2", DEFAULT_GAP)).toBeNull();
    const euro = { ...floor("c2c", "65"), currency: "EUR" } as RateFloorOutput;
    expect(throughLens(euro, "w2", DEFAULT_GAP)).toBeNull();
  });
});

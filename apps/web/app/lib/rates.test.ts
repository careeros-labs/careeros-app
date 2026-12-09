import type { PayOut, TaxTermsFact } from "@careeros/api-client";
import { describe, expect, it } from "vitest";

import {
  DEFAULT_GAP,
  estimateLine,
  floorLine,
  rateFamily,
  toCents,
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
  it("lowers C2C and 1099 to a W2 range", () => {
    expect(estimateLine(hourly("70"), terms("c2c"), DEFAULT_GAP)).toBe(
      "≈ $53–60/hr W2 (rule of thumb)",
    );
    expect(estimateLine(hourly("70", "75"), terms("1099"), DEFAULT_GAP)).toBe(
      "≈ $53–64/hr W2 (rule of thumb)",
    );
  });

  it("raises W2 to a C2C range", () => {
    expect(estimateLine(hourly("56"), terms("w2"), { min: 15, max: 20 })).toBe(
      "≈ $66–70/hr C2C (rule of thumb)",
    );
  });

  it("uses the edited range and shows one number when the range is one value", () => {
    expect(estimateLine(hourly("100"), terms("c2c"), { min: 20, max: 20 })).toBe(
      "≈ $80/hr W2 (rule of thumb)",
    );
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
    expect(floorLine(hourly("55", "60"), terms("c2c"), [floor("c2c", "65")])).toBe(
      "Below your $65 C2C floor",
    );
    expect(floorLine(hourly("60", "70"), terms("c2c"), [floor("c2c", "65")])).toBe(
      "Your $65 C2C floor is inside this range",
    );
    expect(floorLine(hourly("65.50"), terms("c2c"), [floor("c2c", "65.50")])).toBe(
      "Meets your $65.50 C2C floor",
    );
  });

  it("never compares across tax terms or periods", () => {
    expect(floorLine(hourly("70"), terms("c2c"), [floor("w2", "65")])).toBeNull();
    expect(floorLine(hourly("70"), terms("c2c"), [floor("c2c", "140000", "year")])).toBeNull();
    expect(floorLine(null, terms("c2c"), [floor("c2c", "65")])).toBeNull();
  });
});

import type { Money, PayOut } from "@careeros/api-client";
import { afterEach, describe, expect, it } from "vitest";

import { setLocale } from "../../lib/locale";
import { formatPay, kindLabel, payLine, seenText } from "./format";

const usd = (amount: string, period: Money["period"]): Money => ({
  amount,
  currency: "USD",
  period,
});
const pay = (min: Money | null, max: Money | null, quote: string | null = null): PayOut => ({
  min,
  max,
  quote,
});

describe("formatPay", () => {
  it("says Pay not stated when pay is null or has no amount", () => {
    expect(formatPay(null)).toBe("Pay not stated");
    expect(formatPay(pay(null, null))).toBe("Pay not stated");
  });

  it("shows an hourly rate with its period, cents only when there are some", () => {
    expect(formatPay(pay(usd("70", "hour"), usd("70", "hour")))).toBe("$70/hr");
    expect(formatPay(pay(usd("70.50", "hour"), null))).toBe("From $70.50/hr");
  });

  it("shows a yearly range in thousands", () => {
    expect(formatPay(pay(usd("145000", "year"), usd("160000", "year")))).toBe("$145k–$160k/yr");
    expect(formatPay(pay(null, usd("145000", "year")))).toBe("Up to $145k/yr");
  });

  it("gives each end its own period when the two ends differ", () => {
    expect(formatPay(pay(usd("70", "hour"), usd("145000", "year")))).toBe("$70/hr – $145k/yr");
    expect(formatPay(pay(usd("70", "hour"), usd("70", "year")))).toBe("$70/hr – $70/yr");
  });

  it("keeps big decimal amounts exact (no float maths)", () => {
    expect(formatPay(pay(usd("12345678901234567.89", "month"), null))).toBe(
      "From $12,345,678,901,234,567.89/mo",
    );
  });

  it("shows the amount without a period when the period is unknown", () => {
    expect(formatPay(pay(usd("5000", "unknown"), null))).toBe("From $5,000");
  });

  it("does not crash on a currency code it cannot format", () => {
    expect(formatPay(pay({ amount: "70", currency: "??", period: "hour" }, null))).toBe(
      "From 70 ??/hr",
    );
  });
});

describe("payLine", () => {
  it("says the pay came from the posting when it has a quote", () => {
    expect(payLine(pay(usd("70", "hour"), usd("75", "hour"), "$70-75/hr on C2C"))).toBe(
      "$70–$75/hr · from the posting",
    );
  });

  it("adds no source when there is no quote, and never for unknown pay", () => {
    expect(payLine(pay(usd("70", "hour"), null))).toBe("From $70/hr");
    expect(payLine(null)).toBe("Pay not stated");
  });
});

describe("kindLabel", () => {
  it("names each company kind in plain words, and nothing for unknown", () => {
    expect(kindLabel("staffing_agency")).toBe("Staffing agency");
    expect(kindLabel("prime_vendor")).toBe("Prime vendor");
    expect(kindLabel("employer")).toBe("Employer");
    expect(kindLabel("implementation_partner")).toBe("Implementation partner");
    expect(kindLabel("consulting")).toBe("Consulting");
    expect(kindLabel("unknown")).toBeNull();
  });
});

describe("seenText", () => {
  const now = new Date("2026-12-10T12:00:00Z");

  it("counts days from posted_at", () => {
    expect(
      seenText({ posted_at: "2026-12-07T09:00:00Z", first_seen_at: "2026-12-09T00:00:00Z" }, now),
    ).toBe("Posted 3 days ago");
    expect(seenText({ posted_at: "2026-12-10T08:00:00Z", first_seen_at: "" }, now)).toBe(
      "Posted today",
    );
  });

  it("says when a job on a paused board was last seen open, never that it closed", () => {
    const seen = { posted_at: "2026-12-07T09:00:00Z", first_seen_at: "2026-12-09T00:00:00Z" };
    expect(seenText({ ...seen, unchecked_since: "2026-12-09T12:00:00Z" }, now)).toBe(
      "Posted 3 days ago · Not checked since Dec 9: its board is paused",
    );
    expect(seenText({ ...seen, unchecked_since: null }, now)).toBe("Posted 3 days ago");
  });

  it("names the board when its terms ask for it (via Remote OK)", () => {
    const seen = { posted_at: "2026-12-07T09:00:00Z", first_seen_at: "2026-12-09T00:00:00Z" };
    expect(seenText({ ...seen, via: "Remote OK" }, now)).toBe("Posted 3 days ago · via Remote OK");
    expect(seenText({ ...seen, via: null }, now)).toBe("Posted 3 days ago");
  });

  it("falls back to first_seen_at, and says so, when posted_at is missing", () => {
    expect(seenText({ posted_at: null, first_seen_at: "2026-12-09T10:00:00Z" }, now)).toBe(
      "Found yesterday",
    );
  });
});

describe("pay in the person's own locale (CO-FND-13)", () => {
  afterEach(() => setLocale("en-US"));

  it("writes the same amount with the person's digit groups; the currency stays the job's", () => {
    const big = pay(usd("1234567.5", "hour"), null);
    expect(formatPay(big)).toBe("From $1,234,567.50/hr");
    setLocale("en-IN");
    expect(formatPay(big)).toBe("From $12,34,567.50/hr");
  });

  it("falls back to en-US for a locale the browser cannot use", () => {
    setLocale("xx-invalid-");
    expect(formatPay(pay(usd("70", "hour"), null))).toBe("From $70/hr");
  });
});

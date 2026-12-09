import { describe, expect, it } from "vitest";

import { catchUpMonth, choiceOutcome, monthsUntil, runwayMonths } from "./runway";

const plan = { savings: 30000, monthlyCosts: 5000, months: 12 };
// $65/h C2C now, or wait 2 months for $75/h C2C; yearly values in salary dollars.
const now = { yearlyValue: 102000, startMonth: 0 };
const wait = { yearlyValue: 117600, startMonth: 2 };

describe("runway", () => {
  it("g6_runway_is_savings_divided_by_monthly_costs_rounded_down", () => {
    expect(runwayMonths(30000, 5000)).toBe(6);
    expect(runwayMonths(30000, 7000)).toBe(4.2); // 4.28...: never claim more time than there is
    expect(runwayMonths(0, 5000)).toBe(0);
  });

  it("g6_money_is_counted_in_cents_so_dollars_never_drift", () => {
    // In plain floats 0.3 / 0.1 is 2.9999..., which would read as 2.9 months.
    expect(runwayMonths(0.3, 0.1)).toBe(3);
    expect(runwayMonths(1000.1, 333.37)).toBe(2.9);
    const used = choiceOutcome(
      { yearlyValue: 1, startMonth: 3 },
      { savings: 1, monthlyCosts: 0.1, months: 3 },
    );
    expect([used.savingsUsed, used.savingsLeft]).toEqual([0.3, 0.7]);
  });

  it("g6_no_monthly_costs_means_no_runway_limit", () => {
    expect(runwayMonths(30000, 0)).toBeNull();
  });

  it("g6_taking_now_earns_every_month_and_uses_no_savings", () => {
    expect(choiceOutcome(now, plan)).toEqual({
      paidMonths: 12,
      total: 102000,
      savingsUsed: 0,
      savingsLeft: 30000,
      runsOut: false,
    });
  });

  it("g6_waiting_two_months_earns_ten_and_spends_two_months_of_costs", () => {
    expect(choiceOutcome(wait, plan)).toEqual({
      paidMonths: 10,
      total: 98000,
      savingsUsed: 10000,
      savingsLeft: 20000,
      runsOut: false,
    });
  });

  it("g6_a_wait_longer_than_the_runway_runs_out_of_savings", () => {
    const long = choiceOutcome({ yearlyValue: 117600, startMonth: 7 }, plan);
    expect(long.savingsLeft).toBe(-5000);
    expect(long.runsOut).toBe(true);
  });

  it("g6_a_start_after_the_horizon_earns_nothing_in_it", () => {
    expect(choiceOutcome({ yearlyValue: 117600, startMonth: 15 }, plan).total).toBe(0);
  });

  it("g6_waiting_for_more_draws_level_in_month_16", () => {
    // 117,600 × (t − 2) = 102,000 × t → t = 235,200 ÷ 15,600 = 15.08, so by the end of month 16.
    expect(catchUpMonth(now, wait)).toBe(16);
    expect(catchUpMonth(wait, now)).toBe(16);
  });

  it("g6_an_exact_catch_up_month_is_not_rounded_up", () => {
    // 120,000 × (t − 2) = 100,000 × t → t = 12 exactly.
    expect(
      catchUpMonth({ yearlyValue: 100000, startMonth: 0 }, { yearlyValue: 120000, startMonth: 2 }),
    ).toBe(12);
  });

  it("g6_waiting_for_the_same_or_less_never_catches_up", () => {
    expect(catchUpMonth(now, { yearlyValue: 102000, startMonth: 2 })).toBeNull();
    expect(catchUpMonth(now, { yearlyValue: 90000, startMonth: 2 })).toBeNull();
    expect(catchUpMonth(now, { yearlyValue: 117600, startMonth: 0 })).toBeNull();
  });

  it("g6_an_offer_start_date_counts_as_whole_months_from_today_rounded_up", () => {
    expect(monthsUntil("2027-01-31", "2026-12-09")).toBe(2);
    expect(monthsUntil("2027-01-05", "2026-12-09")).toBe(1);
    expect(monthsUntil("2026-12-09", "2026-12-09")).toBe(0);
    expect(monthsUntil("2026-11-01", "2026-12-09")).toBe(0);
    expect(monthsUntil(null, "2026-12-09")).toBe(0);
  });
});

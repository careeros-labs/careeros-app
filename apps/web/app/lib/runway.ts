// "Take this now or wait for more?" in plain dollars. Pay is a yearly value in salary dollars (the
// rate converter's unit, before income tax); savings and costs are cash the person types.
export type Choice = { yearlyValue: number; startMonth: number };
export type Plan = { savings: number; monthlyCosts: number; months: number };

// Dollars come in as typed (2 decimals at most) and are counted in whole cents, which add and
// multiply exactly; a float sum like 0.1 × 3 would give 0.30000000000000004.
const cents = (dollars: number) => Math.round(dollars * 100);

/** Months the savings cover with no pay, rounded down to a tenth; null when there are no costs. */
export function runwayMonths(savings: number, monthlyCosts: number): number | null {
  const costs = cents(monthlyCosts);
  if (costs <= 0) return null;
  const tenths = cents(savings) * 10;
  return (tenths - (tenths % costs)) / costs / 10;
}

/** What one choice brings over the plan's months, and the savings spent before its pay starts. */
export function choiceOutcome(choice: Choice, plan: Plan) {
  const paidMonths = Math.max(0, plan.months - choice.startMonth);
  const used = cents(plan.monthlyCosts) * choice.startMonth;
  const left = cents(plan.savings) - used;
  return {
    paidMonths,
    total: Math.round((cents(choice.yearlyValue) * paidMonths) / 1200),
    savingsUsed: used / 100,
    savingsLeft: left / 100,
    runsOut: left < 0,
  };
}

/**
 * The month (counted from now) by whose end the later-starting choice has brought as much in total
 * as the earlier one; null when it never does (it pays the same or less, or both start together).
 */
export function catchUpMonth(a: Choice, b: Choice): number | null {
  const [early, late] = a.startMonth <= b.startMonth ? [a, b] : [b, a];
  if (late.startMonth === early.startMonth || late.yearlyValue <= early.yearlyValue) return null;
  // late × (t − late start) = early × (t − early start), solved for t.
  const [lateValue, earlyValue] = [cents(late.yearlyValue), cents(early.yearlyValue)];
  const owed = lateValue * late.startMonth - earlyValue * early.startMonth;
  return Math.ceil(owed / (lateValue - earlyValue));
}

/** Whole months from `today` until `start` (both YYYY-MM-DD), rounded up; 0 when started or unknown. */
export function monthsUntil(start: string | null | undefined, today: string): number {
  if (!start) return 0;
  const [sy, sm, sd] = start.split("-").map(Number) as [number, number, number];
  const [ty, tm, td] = today.split("-").map(Number) as [number, number, number];
  return Math.max(0, (sy - ty) * 12 + (sm - tm) + (sd > td ? 1 : 0));
}

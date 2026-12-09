// "Take this now or wait for more?" in plain dollars. Pay is a yearly value in salary dollars (the
// rate converter's unit, before income tax); savings and costs are cash the person types.
export type Choice = { yearlyValue: number; startMonth: number };
export type Plan = { savings: number; monthlyCosts: number; months: number };

/** Months the savings cover with no pay, rounded down to a tenth; null when there are no costs. */
export function runwayMonths(savings: number, monthlyCosts: number): number | null {
  if (monthlyCosts <= 0) return null;
  return Math.floor((savings * 10) / monthlyCosts) / 10;
}

/** What one choice brings over the plan's months, and the savings spent before its pay starts. */
export function choiceOutcome(choice: Choice, plan: Plan) {
  const paidMonths = Math.max(0, plan.months - choice.startMonth);
  const savingsUsed = plan.monthlyCosts * choice.startMonth;
  const savingsLeft = plan.savings - savingsUsed;
  return {
    paidMonths,
    total: Math.round((choice.yearlyValue * paidMonths) / 12),
    savingsUsed,
    savingsLeft,
    runsOut: savingsLeft < 0,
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
  const owed = late.yearlyValue * late.startMonth - early.yearlyValue * early.startMonth;
  return Math.ceil(owed / (late.yearlyValue - early.yearlyValue));
}

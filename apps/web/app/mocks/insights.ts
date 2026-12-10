import type { InsightsOut, Period, Rate, StageCount } from "@careeros/api-client";

// Fictional numbers for the mock API and the tests. The texts and ranges are what the API
// writes for these counts (95% Wilson range; a percent only from 30).
function rate(numerator: number, denominator: number, text: string, range?: [number, number]) {
  const enough = denominator >= 30;
  return {
    numerator,
    denominator,
    rate: enough ? numerator / denominator : null,
    wilson_low: range ? range[0] : null,
    wilson_high: range ? range[1] : null,
    enough_data: enough,
    maturity: "still_open",
    text,
  } satisfies Rate;
}

function stages(counts: Partial<Record<StageCount["stage"], number>>): StageCount[] {
  return Object.entries(counts).map(([stage, count]) => ({
    stage: stage as StageCount["stage"],
    count,
  }));
}

const none = rate(0, 0, "0 of 0");

function insights(days: Period, rest: Partial<InsightsOut>): InsightsOut {
  return {
    days,
    since: "2026-11-09T12:00:00Z",
    saved: 0,
    applied: 0,
    stages: [],
    applied_to_reply: none,
    applied_to_interview: none,
    interview_to_offer: none,
    replied_by_day: [7, 14, 30].map((day) => ({ day, rate: none })),
    median_days_to_first_reply: null,
    timed_replies: 0,
    by_source: [],
    by_tax_term: [],
    by_poster_kind: [],
    weekly: [],
    ...rest,
  };
}

export const EMPTY_INSIGHTS = insights(30, {});

export const INSIGHTS: Record<Period, InsightsOut> = {
  7: insights(7, {
    saved: 2,
    applied: 3,
    stages: stages({ applied: 2, screening: 1 }),
    applied_to_reply: rate(1, 3, "1 of 3"),
    applied_to_interview: rate(0, 3, "0 of 3"),
  }),
  30: insights(30, {
    saved: 12,
    applied: 23,
    stages: stages({ applied: 10, screening: 3, interview: 4, offer: 1, rejected: 3, ghosted: 2 }),
    applied_to_reply: rate(9, 23, "9 of 23 (22-59%)", [0.2216, 0.5921]),
    applied_to_interview: rate(5, 23, "5 of 23 (10-42%)", [0.0966, 0.419]),
    interview_to_offer: rate(1, 5, "1 of 5 (4-62%)", [0.0362, 0.6245]),
    replied_by_day: [
      { day: 7, rate: rate(6, 20, "6 of 20 (15-52%)", [0.1455, 0.519]) },
      { day: 14, rate: rate(3, 4, "3 of 4") },
      { day: 30, rate: none },
    ],
    timed_replies: 4,
    weekly: [
      { week_start: "2026-11-09", applied: 5 },
      { week_start: "2026-11-16", applied: 6 },
      { week_start: "2026-11-23", applied: 4 },
      { week_start: "2026-11-30", applied: 6 },
      { week_start: "2026-12-07", applied: 2 },
    ],
  }),
  90: insights(90, {
    saved: 40,
    applied: 64,
    stages: stages({ applied: 30, interview: 9, offer: 1, rejected: 14, ghosted: 10 }),
    applied_to_reply: rate(25, 64, "39% (28-51%)", [0.2806, 0.5131]),
    applied_to_interview: rate(12, 64, "19% (11-30%)", [0.1106, 0.2997]),
    interview_to_offer: rate(1, 9, "1 of 9 (2-43%)", [0.0199, 0.435]),
    median_days_to_first_reply: 6,
    timed_replies: 25,
  }),
};

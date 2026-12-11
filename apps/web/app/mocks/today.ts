import type { InterviewOut, TodayApplication, TodayOut } from "@careeros/api-client";

import { makeApplication } from "./applications";
import { makeRound } from "./rounds";

// Fictional Today answers for the mock API and the tests.
export function makeTodayApplication(overrides: Partial<TodayApplication> = {}): TodayApplication {
  const app: TodayApplication = {
    id: "0193b0a0-0000-7000-8000-0000000000f1",
    job_id: "0193b0a0-0000-7000-8000-00000000a001",
    job_title: "Senior Data Engineer",
    company_name: "Acme Analytics",
    stage: "applied",
    waiting_since: "2026-11-27T09:00:00Z",
    days_waiting: 12,
    next_step: "",
    ...overrides,
  };
  return {
    ...app,
    next_step:
      overrides.next_step ??
      `Send ${app.company_name} a short note: you applied ${app.days_waiting} days ago and are still interested.`,
  };
}

export function makeInterview(overrides: Partial<InterviewOut> = {}): InterviewOut {
  return { ...makeRound(), job: makeApplication().job, ...overrides };
}

/** Empty lists unless a test fills them; the counts follow the lists. */
export function makeToday(overrides: Partial<Omit<TodayOut, "counts">> = {}): TodayOut {
  const lists = {
    follow_ups_due: [],
    new_matches: [],
    saved_not_applied: [],
    interviews_soon: [],
    debriefs_due: [],
    reviews_due: [],
    round_nudges: [],
    ...overrides,
  };
  return {
    ...lists,
    counts: {
      follow_ups_due: lists.follow_ups_due.length,
      new_matches: lists.new_matches.length,
      saved_not_applied: lists.saved_not_applied.length,
      interviews_soon: lists.interviews_soon.length,
      maybe_ghosted: 0,
      debriefs_due: lists.debriefs_due.length,
      reviews_due: lists.reviews_due.length,
    },
  };
}

// Demo only: the work-status answer waits for "still true" until the person confirms it on Today.
export const demoLegal = {
  stale: true,
  question: "Are you legally authorized to work in the United States?",
};

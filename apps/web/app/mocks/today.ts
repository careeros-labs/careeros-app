import type { InterviewOut, TodayApplication, TodayOut } from "@careeros/api-client";

// Fictional Today answers for the mock API and the tests.
export function makeTodayApplication(overrides: Partial<TodayApplication> = {}): TodayApplication {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000f1",
    job_id: "0193b0a0-0000-7000-8000-00000000a001",
    job_title: "Senior Data Engineer",
    company_name: "Acme Analytics",
    stage: "applied",
    waiting_since: "2026-11-27T09:00:00Z",
    days_waiting: 12,
    next_step:
      "Send Acme Analytics a short note: you applied 12 days ago and are still interested.",
    ...overrides,
  };
}

export function makeInterview(overrides: Partial<InterviewOut> = {}): InterviewOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000e1",
    application_id: "0193b0a0-0000-7000-8000-0000000000f2",
    round_type: "client_technical",
    format: "video",
    starts_at: "2026-12-11T15:00:00Z",
    ends_at: null,
    other_tz: "America/Chicago",
    outcome: "pending",
    with_whom: null,
    location: null,
    meeting_link: null,
    notes: null,
    created_at: "2026-12-08T09:00:00Z",
    updated_at: "2026-12-08T09:00:00Z",
    version: 1,
    job: {
      id: "0193b0a0-0000-7000-8000-00000000a002",
      title: "Java Backend Developer",
      company_name: "Example Bank",
      workplace: "hybrid",
    },
    ...overrides,
  };
}

/** Empty lists unless a test fills them; the counts follow the lists. */
export function makeToday(overrides: Partial<Omit<TodayOut, "counts">> = {}): TodayOut {
  const lists = {
    follow_ups_due: [],
    new_matches: [],
    saved_not_applied: [],
    interviews_soon: [],
    ...overrides,
  };
  return {
    ...lists,
    counts: {
      follow_ups_due: lists.follow_ups_due.length,
      new_matches: lists.new_matches.length,
      saved_not_applied: lists.saved_not_applied.length,
      interviews_soon: lists.interviews_soon.length,
    },
  };
}

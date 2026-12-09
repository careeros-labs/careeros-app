import type { JobCard, JobDetail, JobSearchOut } from "@careeros/api-client";

// Fictional jobs for the mock API and the tests. Never real companies or people.
const unknownFact = { value: null, quote: null, source: null, confidence: null };

export function makeJob(overrides: Partial<JobDetail> = {}): JobDetail {
  return {
    id: "0193b0a0-0000-7000-8000-00000000a001",
    title: "Senior Data Engineer",
    company: {
      id: "0193b0a0-0000-7000-8000-00000000c001",
      name: "Acme Analytics",
      kind: "employer",
      kind_quote: null,
    },
    company_as_given: unknownFact,
    locations: ["Austin, TX"],
    workplace: "remote",
    workplace_quote: null,
    employment_type: {
      value: ["contract"],
      quote: "This is a 12 month contract.",
      source: "rules",
      confidence: 0.9,
    },
    tax_terms: { value: ["c2c", "w2"], quote: "C2C or W2", source: "rules", confidence: 0.9 },
    level: unknownFact,
    pay: {
      min: { amount: "70", currency: "USD", period: "hour" },
      max: { amount: "75", currency: "USD", period: "hour" },
      quote: "$70-75/hr on C2C",
    },
    end_client: unknownFact,
    posted_at: "2026-12-07T09:00:00Z",
    first_seen_at: "2026-12-07T10:00:00Z",
    fit: null,
    closed: false,
    my_application: null,
    quality_flags: [],
    work_authorization: {
      citizenship: unknownFact,
      sponsorship: unknownFact,
      clearance: unknownFact,
      export_control: unknownFact,
    },
    description: "Build data pipelines in Python and Spark.\nWork with the analytics team.",
    apply_url: "https://jobs.example.com/acme/apply/1",
    source: { name: "Greenhouse", url: "https://boards.example.com/acme/jobs/1" },
    activity: { days_open: 3 },
    skills: {
      required: [
        { name: "Python", quote: "Build data pipelines in Python and Spark.", have: true },
        { name: "Spark", quote: "Build data pipelines in Python and Spark.", have: false },
      ],
      nice_to_have: [],
      summary: "You match 1 of 2 required skills.",
    },
    ...overrides,
  };
}

export const JOBS: JobDetail[] = [
  makeJob(),
  makeJob({
    id: "0193b0a0-0000-7000-8000-00000000a002",
    title: "Java Backend Developer",
    company: {
      id: "0193b0a0-0000-7000-8000-00000000c002",
      name: "Lakeside Talent Partners",
      kind: "staffing_agency",
      kind_quote: "We are an IT staffing firm hiring for our client.",
    },
    locations: ["Dallas, TX"],
    workplace: "hybrid",
    workplace_quote: "Hybrid, 3 days a week in Dallas",
    quality_flags: [
      {
        code: "asks_fee",
        level: "high",
        reason: "Asks for a fee",
        quote: "A $200 onboarding fee is due before you start.",
      },
      {
        code: "chat_app",
        level: "check",
        reason: "Wants to talk only on a chat app",
        quote: "Message our recruiter on a chat app to apply.",
      },
    ],
    work_authorization: {
      citizenship: {
        value: "usc_gc",
        quote: "US citizens and green card holders only.",
        source: "rules",
        confidence: 0.9,
      },
      sponsorship: {
        value: "not_offered",
        quote: "No visa sponsorship.",
        source: "rules",
        confidence: 0.9,
      },
      clearance: unknownFact,
      export_control: unknownFact,
      note: "General information from the posting text, not legal advice.",
    },
    tax_terms: { value: ["w2"], quote: "W2 only, no C2C", source: "rules", confidence: 0.9 },
    pay: null,
    end_client: {
      value: "Example Bank",
      quote: "Our client, Example Bank, needs…",
      source: "rules",
      confidence: 0.8,
    },
    posted_at: null,
    first_seen_at: "2026-12-09T08:00:00Z",
    description: "Java 21 and Spring services for a payments team.",
    apply_at_source: {
      match: "same_opening",
      job_id: "0193b0a0-0000-7000-8000-00000000a0b1",
      title: "Java Backend Developer",
      company: "Example Bank",
      apply_url: "https://careers.example.com/example-bank/jobs/4521/apply",
      evidence: ["Both postings give requisition ID EB-4521."],
    },
  }),
  makeJob({
    id: "0193b0a0-0000-7000-8000-00000000a003",
    title: "Analytics Manager",
    company: {
      id: "0193b0a0-0000-7000-8000-00000000c003",
      name: "Northwind Health",
      kind: "unknown",
      kind_quote: null,
    },
    locations: ["New York, NY"],
    workplace: "onsite",
    employment_type: unknownFact,
    tax_terms: unknownFact,
    pay: {
      min: { amount: "145000", currency: "USD", period: "year" },
      max: { amount: "160000", currency: "USD", period: "year" },
      quote: null,
    },
    closed: true,
    fit: {
      score: 84,
      label: "good",
      reasons: [
        { fact: "title", status: "match", text: "The title matches “Analytics Manager”." },
        { fact: "workplace", status: "miss", text: "On-site; you asked for remote." },
        { fact: "tax_terms", status: "check", text: "The posting didn't say C2C or W2." },
      ],
    },
    description: "Lead a team of four analysts.",
  }),
];

// A C2C-only hourly job, so the dev app and e2e can show the W2 estimate. Used by the browser mock only.
export const CONTRACT_JOB: JobDetail = makeJob({
  id: "0193b0a0-0000-7000-8000-00000000a004",
  title: "Python Developer",
  company: {
    id: "0193b0a0-0000-7000-8000-00000000c002",
    name: "Lakeside Talent Partners",
    kind: "staffing_agency",
    kind_quote: null,
  },
  tax_terms: { value: ["c2c"], quote: "C2C only", source: "rules", confidence: 0.9 },
  pay: {
    min: { amount: "70", currency: "USD", period: "hour" },
    max: { amount: "70", currency: "USD", period: "hour" },
    quote: "$70/hr C2C",
  },
  posted_at: "2026-12-05T09:00:00Z",
  description: "Python services for a retail client.",
});

export function toCard({
  description: _description,
  source: _source,
  activity: _activity,
  work_authorization: _workAuthorization,
  apply_at_source: _applyAtSource,
  skills: _skills,
  ...card
}: JobDetail): JobCard {
  return card;
}

export function searchPage(items: JobDetail[], nextCursor: string | null = null): JobSearchOut {
  return { items: items.map(toCard), next_cursor: nextCursor, approx_total: items.length };
}

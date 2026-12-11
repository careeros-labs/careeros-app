import type {
  JobCard,
  JobDetail,
  JobRubricOut,
  JobSearchOut,
  OpeningOriginOut,
} from "@careeros/api-client";

// Fictional jobs for the mock API and the tests. Never real companies or people.
const unknownFact = { value: null, quote: null, source: null, confidence: null };

// The fake "today" the mock counts days from, so tests read the same on any day.
const MOCK_NOW = Date.parse("2026-12-10T09:00:00Z");

export function makeJob(overrides: Partial<JobDetail> = {}): JobDetail {
  const job: JobDetail = {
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
    quality: {
      score: 90,
      parts: [
        { code: "days_open", points: 0, reason: "Open 3 days" },
        { code: "pay", points: 0, reason: "Pay given" },
        { code: "place", points: 0, reason: "Place given" },
        { code: "poster", points: 0, reason: "Posted by the employer" },
        { code: "description", points: -10, reason: "Short description (12 words)" },
      ],
    },
    ...overrides,
  };
  if (overrides.activity || overrides.quality) return job;
  // Like the API: days open count from posted_at, else first_seen_at.
  const opened = Date.parse(job.posted_at ?? job.first_seen_at);
  const days = Math.max(0, Math.floor((MOCK_NOW - opened) / 86_400_000));
  const reason = days === 0 ? "Open today" : `Open ${days} ${days === 1 ? "day" : "days"}`;
  return {
    ...job,
    activity: { days_open: days },
    quality: job.quality && {
      ...job.quality,
      parts: job.quality.parts.map((p) => (p.code === "days_open" ? { ...p, reason } : p)),
    },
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
    posted_at: "2026-11-20T09:00:00Z",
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
  employment_type: {
    value: ["contract_to_hire"],
    quote: "Contract-to-hire",
    source: "rules",
    confidence: 0.9,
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

// Three fictional vendors sent one opening; Arjun's mail came first, with the most text and rate.
export const LIKELY_FIRST_COPY: OpeningOriginOut = {
  copies: 3,
  likely_first: {
    job_id: "0193b0a0-0000-7000-8000-00000000b002",
    vendor: "Arjun Rao",
    arrived_at: "2026-12-10T08:00:00Z",
  },
  reasons: [
    "arrived first",
    "most complete text: 7 lines other copies repeat",
    "highest rate seen: $65/hr C2C",
  ],
  highest_rates: [
    { tax_term: "c2c", amount: "65", currency: "USD", vendor: "Arjun Rao" },
    { tax_term: "w2", amount: "50", currency: "USD", vendor: "Sam Lee" },
  ],
  note: "A guess, never a fact.",
};

// A fictional rubric for a data job: Ravi has two stories about Kafka and lists Airflow.
export const JOB_RUBRIC: JobRubricOut = {
  role: {
    role: "Data Engineer",
    target_title: "Data Engineer",
    priorities: [
      {
        name: "SQL",
        weight: "high",
        why: "Most data interviews test SQL first.",
        good_proof: "A query you wrote, with the table size.",
        proof: "none",
        stories: 0,
      },
      {
        name: "Streaming with Kafka or Kinesis",
        weight: "medium",
        why: "Many teams need data in seconds.",
        good_proof: "A stream you ran, with events per second.",
        proof: "proven",
        stories: 2,
      },
    ],
  },
  priorities: [
    {
      kind: "work_authorization",
      name: "No visa sponsorship",
      need: "must",
      quote: "No visa sponsorship is available for this role",
      why: null,
      proof: null,
      stories: 0,
    },
    {
      kind: "skill",
      name: "Kafka",
      need: "must",
      quote: "Strong SQL and Kafka are required.",
      why: null,
      proof: "proven",
      stories: 2,
    },
    {
      kind: "hidden",
      name: "On-call ownership",
      need: "listed",
      quote: "You will provide production support for our pipelines.",
      why: "The posting expects you to keep it running and answer when it breaks.",
      proof: "none",
      stories: 0,
    },
    {
      kind: "skill",
      name: "Airflow",
      need: "nice",
      quote: "Airflow is a plus.",
      why: null,
      proof: "mentioned",
      stories: 0,
    },
  ],
  note: "Read by rules from the posting's own words, not by AI.",
};

/** The rubric for one job. Like the real API, a work-authorization priority comes from the job's own facts: same answer, same quote. */
export function rubricFor(job: JobDetail): JobRubricOut {
  const quote = job.work_authorization.sponsorship.quote;
  const priorities = JOB_RUBRIC.priorities.flatMap((p) =>
    p.kind !== "work_authorization" ? [p] : quote ? [{ ...p, quote }] : [],
  );
  return { ...JOB_RUBRIC, priorities };
}

/** The rule fields every "open to you" answer carries (CO-LEGAL-03). */
export const OPEN_TO_YOU_RULE = {
  rule: "USCIS: Green card holder rights (uscis.gov)",
  rule_link:
    "https://www.uscis.gov/green-card/after-we-grant-your-green-card/rights-and-responsibilities-of-a-green-card-holder-permanent-resident",
  as_of: "2026-12-07",
  note: "Based on what you told us. Not legal advice: ask your DSO or an immigration lawyer.",
};

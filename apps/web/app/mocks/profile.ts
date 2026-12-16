import type {
  BenchCardOut,
  ContactDetails,
  PreferencesOutput,
  ProfileOut,
  ResumeOut,
} from "@careeros/api-client";

// Fictional profile data for the mock API and the tests.
export const PROFILE: ProfileOut = {
  id: "0193b0a0-0000-7000-8000-0000000000d1",
  name: "My profile",
  is_default: true,
  created_at: "2026-12-08T09:00:00Z",
};

export const PREFERENCES: PreferencesOutput = {
  titles: ["Data Engineer"],
  places: ["Austin, TX"],
  workplace: "remote_preferred",
  employment_types: ["contract"],
  tax_terms: ["c2c"],
  rate_floors: [{ tax_term: "c2c", amount: "65", currency: "USD", period: "hour" }],
  skills: ["Python", "Spark"],
  industries: ["Banking"],
  company_types: ["employer"],
};

export const CONTACT: ContactDetails = {
  first_name: "Ravi",
  last_name: "Kumar",
  phone: null,
  phone_consent: false,
  city: "Austin",
  state: "TX",
  country: "United States",
  linkedin_url: "https://www.linkedin.com/in/ravi-example",
  github_url: null,
  website_url: null,
  years_experience: 8,
  current_title: "Data Engineer",
  current_company: "Example Bank",
};

// The server's card for the person above: their own records, checked for private numbers.
export const BENCH_CARD: BenchCardOut = {
  name: "Ravi Kumar",
  title: "Data Engineer",
  years_experience: 8,
  work_status: null,
  available_from: null,
  notice: null,
  location: "Austin, TX",
  workplace: "Remote preferred",
  relocate: null,
  skills: [
    { skill: "Python", level: "mentioned" },
    { skill: "Spark", level: "mentioned" },
  ],
  highlights: [],
  links: [{ label: "LinkedIn", url: "https://www.linkedin.com/in/ravi-example" }],
  missing: ["your start date (answer bank)", "a confirmed story for a skill (Evidence)"],
};

export function makeResume(overrides: Partial<ResumeOut> = {}): ResumeOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000e1",
    filename: "ravi-resume.pdf",
    content_type: "application/pdf",
    size_bytes: 245_760,
    line_count: 3,
    scanned: false,
    created_at: "2026-12-08T10:00:00Z",
    ...overrides,
  };
}

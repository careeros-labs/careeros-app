import { profileFromSnapshot } from "./fill-snapshot";

// A made-up person, shaped like the API's fill snapshot. Development builds fill with it instead
// of the user's profile, always with this label; production builds never contain it.
export const SAMPLE_LABEL = "Sample data (Ravi Kumar), not your profile. Don't submit.";

export const SAMPLE_SNAPSHOT = {
  first_name: "Ravi",
  last_name: "Kumar",
  full_name: "Ravi Kumar",
  email: "ravi@example.com",
  phone: "+1 555 0199",
  city: "Austin",
  state: "Texas",
  country: "United States",
  linkedin_url: "https://www.linkedin.com/in/ravi-kumar-example",
  github_url: "https://github.com/ravi-example",
  website_url: null,
  years_experience: null,
  current_title: "Senior Data Engineer",
  current_company: "Example Bank",
  rate_expectation: null,
};

// Marked pure so a build that never uses the sample drops it entirely.
export const SAMPLE_PROFILE = /* @__PURE__ */ profileFromSnapshot(SAMPLE_SNAPSHOT);

import type { ProfileSnapshot } from "@careeros/fill-core";

// A made-up person so filling can be tried in development and test builds only; production builds
// leave filling out until the real profile can be read from CareerOS.
export const SAMPLE_LABEL = "Sample data (Ravi Kumar), not your profile. Don't submit.";

export const SAMPLE_PROFILE: ProfileSnapshot = {
  firstName: "Ravi",
  lastName: "Kumar",
  email: "ravi@example.com",
  phone: "+1 555 0199",
  city: "Austin",
  state: "Texas",
  country: "United States",
  linkedin: "https://www.linkedin.com/in/ravi-kumar-example",
  github: "https://github.com/ravi-example",
  currentTitle: "Senior Data Engineer",
  currentCompany: "Example Bank",
};

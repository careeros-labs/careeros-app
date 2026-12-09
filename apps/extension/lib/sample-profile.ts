import type { ProfileSnapshot } from "@careeros/fill-core";

// A made-up person so the shell can be tried. The real profile arrives once extension sign-in
// exists on the backend; until then nothing about the user is read or stored.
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

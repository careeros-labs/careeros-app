import type {
  EmploymentFact,
  JobCard,
  SavedSearchOutFrequency,
  TaxTermsFact,
} from "@careeros/api-client";

export type TaxTerm = NonNullable<TaxTermsFact["value"]>[number];
export type EmploymentType = NonNullable<EmploymentFact["value"]>[number];
export type Workplace = NonNullable<JobCard["workplace"]>;

// Record<...> makes the compiler fail when the API adds a value we have no words for.
export const TAX_TERM_LABELS: Record<TaxTerm, string> = {
  c2c: "C2C",
  w2: "W2",
  "1099": "1099",
  w2_only: "W2 only",
  no_c2c: "No C2C",
  corp_to_corp_ok: "C2C ok",
};

export const WORKPLACE_LABELS: Record<Workplace, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
};

export const EMPLOYMENT_LABELS: Record<EmploymentType, string> = {
  contract: "Contract",
  contract_to_hire: "Contract-to-hire",
  full_time: "Full-time",
  part_time: "Part-time",
  temporary: "Temporary",
  internship: "Internship",
};

export const FREQUENCY_LABELS: Record<SavedSearchOutFrequency, string> = {
  daily: "Daily",
  weekly: "Weekly",
};

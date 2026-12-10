import type {
  CitizenshipFact,
  ClearanceFact,
  EmploymentFact,
  ExportControlFact,
  JobCard,
  PassInReason,
  PreferencesOutputWorkStatus,
  SavedSearchOutFrequency,
  SponsorshipFact,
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

export type PassReason = NonNullable<PassInReason>;

export const PASS_REASON_LABELS: Record<PassReason, string> = {
  not_my_field: "Not my field",
  too_junior: "Too junior",
  too_senior: "Too senior",
  wrong_place: "Wrong place",
  pay_too_low: "Pay too low",
  no_c2c: "No C2C",
  bad_company: "Bad company",
  other: "Other reason",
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

type Citizenship = NonNullable<CitizenshipFact["value"]>;
type Sponsorship = NonNullable<SponsorshipFact["value"]>;
type Clearance = NonNullable<ClearanceFact["value"]>;
type ExportControl = NonNullable<ExportControlFact["value"]>;

export const CITIZENSHIP_LABELS: Record<Citizenship, string> = {
  usc: "US citizens only",
  usc_gc: "US citizens or green card holders",
  us_person: "US persons only",
};

// The Justice Department's page on green card holders' job rights: citizens-only posts, document abuse.
export const GREEN_CARD_RIGHTS_URL =
  "https://www.justice.gov/crt/lawful-permanent-residents-employment-rights-under-immigration-and-nationality-act";

export const SPONSORSHIP_LABELS: Record<Sponsorship, string> = {
  offered: "Offered",
  not_offered: "Not offered",
  unclear: "Unclear",
};

export const CLEARANCE_LABELS: Record<Clearance, string> = {
  required: "Required",
  preferred: "Preferred",
};

export const EXPORT_CONTROL_LABELS: Record<ExportControl, string> = {
  mentioned: "Mentioned",
};

export const FREQUENCY_LABELS: Record<SavedSearchOutFrequency, string> = {
  daily: "Daily",
  weekly: "Weekly",
};

export type WorkStatus = NonNullable<PreferencesOutputWorkStatus>;

// The person's own word for their work status, never guessed.
export const WORK_STATUS_LABELS: Record<WorkStatus, string> = {
  citizen: "US citizen",
  green_card: "Green card holder",
  h1b: "H-1B",
  opt: "F-1 OPT",
  stem_opt: "F-1 STEM OPT",
  h4_ead: "H-4 EAD",
  other: "Other",
};

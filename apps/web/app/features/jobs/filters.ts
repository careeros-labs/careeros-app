import { PostedWithin, type SearchJobsParams, type SearchJobsSort } from "@careeros/api-client";

import { EMPLOYMENT_LABELS, TAX_TERM_LABELS, WORKPLACE_LABELS } from "../../lib/job-labels";

export type JobFilters = Omit<SearchJobsParams, "limit" | "cursor">;

// CO-ING-06: the quality number orders the list, never shown. match = closest to the newest resume.
export const SORTS = ["quality", "match"] as const;
export const SORT_LABELS: Record<SearchJobsSort, string> = {
  newest: "Newest first",
  quality: "Best quality first",
  match: "Best fit first",
};

// The same lengths the API accepts; longer text would only get a 422.
const MAX_Q = 200;
const MAX_LOCATION = 100;
const MAX_PLACE_PART = 60;
const MAX_YEARS = 40;
const KEYS = [
  "q",
  "location",
  "workplace",
  "employment_type",
  "tax_terms",
  "level",
  "posted_within",
  "min_rate",
  "min_rate_unit",
  "watched",
  "max_years",
  "max_education",
  "no_clearance",
  "company_kind",
  "city",
  "state",
  "country",
  "hide_unknown",
  ...([
    "sponsors_visa",
    "no_citizenship_required",
    "hide_staffing",
    "hide_ghost",
    "hide_applied",
    "opt_cpt_ok",
    "nonprofit",
  ] as const),
  "sort",
] as const satisfies readonly (keyof JobFilters)[];

type Level = NonNullable<JobFilters["level"]>[number];
// Every level the API knows, so an unknown one in an old link is dropped.
const LEVELS: Record<Level, string> = {
  internship: "",
  entry_level: "",
  junior: "",
  mid_level: "",
  senior: "",
  staff: "",
  principal: "",
  lead: "",
  architect: "",
  manager: "",
  director: "",
  executive: "",
};
/** "Entry level": the levels a student or new graduate applies for. */
export const ENTRY_LEVELS: Level[] = ["internship", "entry_level", "junior"];

export type Education = NonNullable<JobFilters["max_education"]>;
export const EDUCATION_LABELS: Record<Education, string> = {
  high_school: "High school",
  associate: "Associate",
  bachelor: "Bachelor's",
  master: "Master's",
  doctorate: "Doctorate",
};
type CompanyKind = NonNullable<JobFilters["company_kind"]>[number];
// "unknown" is not a choice: it is what the job does not say.
export const COMPANY_KIND_LABELS: Record<Exclude<CompanyKind, "unknown">, string> = {
  employer: "Employer",
  staffing_agency: "Staffing agency",
  prime_vendor: "Prime vendor",
  implementation_partner: "Implementation partner",
  consulting: "Consulting firm",
};

/** CO-SRCH-02 chips: each one is on or off; on is "true" in the URL. */
export const CHIPS = {
  sponsors_visa: "Sponsors visas",
  no_citizenship_required: "No citizenship needed",
  hide_staffing: "Hide staffing agencies",
  hide_ghost: "Hide likely ghost jobs",
  hide_applied: "Hide jobs I applied to",
  // CO-SRCH-02: the posting's own words (audience.py), never who the person is.
  opt_cpt_ok: "OPT/CPT welcome",
  nonprofit: "Non-profit or cap-exempt",
} as const;
export type ChipKey = keyof typeof CHIPS;
const CHIP_KEYS = Object.keys(CHIPS) as ChipKey[];

function text(url: URLSearchParams, key: string, max: number): string | undefined {
  return url.get(key)?.trim().slice(0, max) || undefined;
}

// A value the API does not know (an old link, a typo) is dropped, never sent and never a crash.
function known<T extends string>(url: URLSearchParams, key: string, allowed: Record<T, string>) {
  const values = [...new Set(url.getAll(key))].filter((v): v is T => Object.hasOwn(allowed, v));
  return values.length > 0 ? values : undefined;
}

export type Floor = { amount: string; period: "hour" | "year" };

/** The person's own floor for the first tax type chosen (else their first floor), per hour or
 * year; undefined when none is saved. */
export function myFloor(
  floors: { amount: string; period: string; tax_term: string }[],
  taxTerms?: string[] | null,
): Floor | undefined {
  const usable = floors.filter(
    (f): f is typeof f & Floor => f.period === "hour" || f.period === "year",
  );
  const found = usable.find((f) => f.tax_term === taxTerms?.[0]) ?? usable[0];
  return found && { amount: found.amount, period: found.period };
}

/** The person's saved job types and tax terms as a starting filter; undefined when none is saved,
 * so nothing is ever invented. */
export function myJobFilters(prefs?: {
  employment_types?: JobFilters["employment_type"];
  tax_terms?: JobFilters["tax_terms"];
}): JobFilters | undefined {
  const employment_type = prefs?.employment_types?.length ? prefs.employment_types : undefined;
  const tax_terms = prefs?.tax_terms?.length ? prefs.tax_terms : undefined;
  return employment_type || tax_terms ? { employment_type, tax_terms } : undefined;
}

/** "$70/hr" or "$145,600/yr". */
export function rateText(rate: number | string, unit?: string): string {
  return `$${Number(rate).toLocaleString("en-US")}/${unit === "year" ? "yr" : "hr"}`;
}

function years(value: string | null): number | undefined {
  const n = Number(value);
  return value !== null && Number.isInteger(n) && n >= 0 && n <= MAX_YEARS ? n : undefined;
}

export function readFilters(url: URLSearchParams): JobFilters {
  const days = url.get("posted_within");
  const rate = Number(url.get("min_rate"));
  const minRate = Number.isFinite(rate) && rate > 0 && rate < 1e7 ? rate : undefined;
  return {
    min_rate: minRate,
    min_rate_unit: url.get("min_rate_unit") === "year" ? "year" : undefined,
    q: text(url, "q", MAX_Q),
    location: text(url, "location", MAX_LOCATION),
    workplace: known(url, "workplace", WORKPLACE_LABELS),
    employment_type: known(url, "employment_type", EMPLOYMENT_LABELS),
    tax_terms: known(url, "tax_terms", TAX_TERM_LABELS),
    level: known(url, "level", LEVELS),
    posted_within: Object.values(PostedWithin).find((d) => String(d) === days),
    watched: url.get("watched") === "true" || undefined,
    ...Object.fromEntries(CHIP_KEYS.map((key) => [key, url.get(key) === "true" || undefined])),
    max_years: years(url.get("max_years")),
    max_education: known(url, "max_education", EDUCATION_LABELS)?.[0],
    no_clearance: url.get("no_clearance") === "true" || undefined,
    company_kind: known(url, "company_kind", COMPANY_KIND_LABELS),
    city: text(url, "city", MAX_PLACE_PART),
    state: text(url, "state", MAX_PLACE_PART),
    country: text(url, "country", MAX_PLACE_PART),
    hide_unknown: url.get("hide_unknown") === "true" || undefined,
    sort: SORTS.find((s) => s === url.get("sort")),
  };
}

/** The URL with these filters; other parameters (the view, the open job) stay as they are. */
export function writeFilters(filters: JobFilters, current: URLSearchParams): URLSearchParams {
  const url = new URLSearchParams(current);
  for (const key of KEYS) url.delete(key);
  for (const key of KEYS) {
    const value = filters[key];
    for (const v of Array.isArray(value) ? value : [value]) {
      if (v !== undefined && v !== null && v !== "" && v !== false) url.append(key, String(v));
    }
  }
  return url;
}

export function toggleValue<T>(list: T[] | null | undefined, value: T): T[] {
  return list?.includes(value) ? list.filter((v) => v !== value) : [...(list ?? []), value];
}

/** The sort and the pay unit alone are not filters: they hide nothing. */
export function hasFilters({ sort: _sort, min_rate_unit: _unit, ...filters }: JobFilters): boolean {
  return Object.values(filters).some((v) => (Array.isArray(v) ? v.length > 0 : v != null));
}

/** The filters in a few words, such as "python · C2C · Remote · Last 7 days". */
export function describeFilters(filters: JobFilters): string {
  const { q, tax_terms, employment_type, workplace, location, posted_within, watched } = filters;
  const days = posted_within === 1 ? "Last 1 day" : `Last ${posted_within} days`;
  const words = [
    q,
    ...(tax_terms ?? []).map((t) => TAX_TERM_LABELS[t]),
    ...(employment_type ?? []).map((t) => EMPLOYMENT_LABELS[t]),
    ...(workplace ?? []).map((w) => WORKPLACE_LABELS[w]),
    location,
    filters.city,
    filters.state,
    filters.country,
    posted_within ? days : null,
    watched ? "Only watched" : null,
    ...CHIP_KEYS.filter((key) => filters[key]).map((key) => CHIPS[key]),
  ];
  return words.filter(Boolean).join(" · ") || "All jobs";
}

// The API takes names up to 100 characters; a longer summary is cut at a word.
const MAX_NAME = 100;

export function defaultSearchName(filters: JobFilters): string {
  const summary = describeFilters(filters);
  if (summary.length <= MAX_NAME) return summary;
  const cut = summary.slice(0, MAX_NAME - 1);
  const space = cut.lastIndexOf(" ");
  return `${space > 0 ? cut.slice(0, space) : cut}…`;
}

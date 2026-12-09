import { PostedWithin, type SearchJobsParams } from "@careeros/api-client";

import { EMPLOYMENT_LABELS, TAX_TERM_LABELS, WORKPLACE_LABELS } from "../../lib/job-labels";

export type JobFilters = Omit<SearchJobsParams, "limit" | "cursor">;

// The same lengths the API accepts; longer text would only get a 422.
const MAX_Q = 200;
const MAX_LOCATION = 100;
const KEYS = [
  "q",
  "location",
  "workplace",
  "employment_type",
  "tax_terms",
  "posted_within",
] as const satisfies readonly (keyof JobFilters)[];

function text(url: URLSearchParams, key: string, max: number): string | undefined {
  return url.get(key)?.trim().slice(0, max) || undefined;
}

// A value the API does not know (an old link, a typo) is dropped, never sent and never a crash.
function known<T extends string>(url: URLSearchParams, key: string, allowed: Record<T, string>) {
  const values = [...new Set(url.getAll(key))].filter((v): v is T => Object.hasOwn(allowed, v));
  return values.length > 0 ? values : undefined;
}

export function readFilters(url: URLSearchParams): JobFilters {
  const days = url.get("posted_within");
  return {
    q: text(url, "q", MAX_Q),
    location: text(url, "location", MAX_LOCATION),
    workplace: known(url, "workplace", WORKPLACE_LABELS),
    employment_type: known(url, "employment_type", EMPLOYMENT_LABELS),
    tax_terms: known(url, "tax_terms", TAX_TERM_LABELS),
    posted_within: Object.values(PostedWithin).find((d) => String(d) === days),
  };
}

/** The URL with these filters; other parameters (the view, the open job) stay as they are. */
export function writeFilters(filters: JobFilters, current: URLSearchParams): URLSearchParams {
  const url = new URLSearchParams(current);
  for (const key of KEYS) url.delete(key);
  for (const key of KEYS) {
    const value = filters[key];
    for (const v of Array.isArray(value) ? value : [value]) {
      if (v !== undefined && v !== null && v !== "") url.append(key, String(v));
    }
  }
  return url;
}

export function toggleValue<T>(list: T[] | null | undefined, value: T): T[] {
  return list?.includes(value) ? list.filter((v) => v !== value) : [...(list ?? []), value];
}

export function hasFilters(filters: JobFilters): boolean {
  return Object.values(filters).some((v) => (Array.isArray(v) ? v.length > 0 : v != null));
}

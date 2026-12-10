import {
  type SearchFilters,
  getSearchJobsQueryKey,
  searchJobs,
  useListSavedSearches,
} from "@careeros/api-client";
import { useQueries } from "@tanstack/react-query";

import type { JobFilters } from "./filters";

// Jobs v3: saved searches as tabs, each with its real count (the search's own approx_total);
// no count is shown until it is known. Choosing one sets the page's filters.

const KEYS = [
  "q",
  "location",
  "workplace",
  "employment_type",
  "tax_terms",
  "posted_within",
  "level",
] as const;

/** The saved filters as page filters, without empty values. */
function asFilters(saved: SearchFilters): JobFilters {
  const out: Record<string, unknown> = {};
  for (const key of KEYS) {
    const value = saved[key];
    if (value !== null && value !== undefined && !(Array.isArray(value) && value.length === 0)) {
      out[key] = value;
    }
  }
  return out as JobFilters;
}

function same(a: JobFilters, b: JobFilters): boolean {
  const pick = (f: JobFilters) =>
    JSON.stringify(KEYS.map((k) => (f as Record<string, unknown>)[k] ?? null));
  return pick(a) === pick(b);
}

const tab = (on: boolean) =>
  `inline-flex min-h-11 items-center gap-1.5 rounded-lg px-3 font-semibold ${
    on ? "bg-surface text-primary shadow-sm" : "text-muted hover:bg-soft"
  }`;

export function SavedViewTabs({
  current,
  onPick,
}: {
  current: JobFilters;
  onPick: (filters: JobFilters) => void;
}) {
  const saved = useListSavedSearches();
  const views = (saved.data ?? []).map((s) => ({
    id: s.id,
    name: s.name,
    filters: asFilters(s.filters),
  }));
  const counts = useQueries({
    queries: views.map((v) => ({
      queryKey: [...getSearchJobsQueryKey({ ...v.filters, limit: 1 }), "count"],
      queryFn: () => searchJobs({ ...v.filters, limit: 1 }),
    })),
  });
  if (views.length === 0) return null;
  const chosen = views.find((v) => same(v.filters, current));
  return (
    <nav aria-label="Saved views" className="flex gap-1 overflow-x-auto">
      <button
        type="button"
        aria-pressed={!chosen}
        onClick={() => onPick({})}
        className={tab(!chosen)}
      >
        All jobs
      </button>
      {views.map((v, i) => {
        const total = counts[i]?.data?.approx_total;
        return (
          <button
            key={v.id}
            type="button"
            aria-pressed={chosen?.id === v.id}
            onClick={() => onPick(v.filters)}
            className={tab(chosen?.id === v.id)}
          >
            <bdi>{v.name}</bdi>
            {total !== undefined && (
              <span className="rounded-full bg-primary-soft px-1.5 text-small">{total}</span>
            )}
          </button>
        );
      })}
    </nav>
  );
}

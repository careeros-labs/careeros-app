import { ApiError, getSearchJobsQueryKey, searchJobs } from "@careeros/api-client";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";

import { SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { CompareToggle } from "./compare-picker";
import { type JobFilters, hasFilters, rateText } from "./filters";
import { JobCard } from "./job-card";
import { ProfileBanner } from "./profile-banner";
import { JobRow } from "./job-row";
import { BulkBar } from "./bulk-bar";
import { DealSheet } from "./deal-sheet";
import { JobsTable } from "./jobs-table";
import { PassButton } from "./pass-button";
import { Skeleton } from "./skeleton";

const PAGE_SIZE = 25;

// orval makes no infinite-query hook for this API, so the generated searchJobs and its key are used here.
function useJobPages(filters: JobFilters, onlyNew: boolean, visited: boolean) {
  const asked = { ...filters, since: onlyNew ? ("last_visit" as const) : undefined };
  return useInfiniteQuery({
    queryKey: [...getSearchJobsQueryKey(asked), "pages"],
    // "Only new" is measured from the visit the server moves on opening, so it waits for that.
    enabled: !onlyNew || visited,
    queryFn: ({ pageParam, signal }) =>
      searchJobs({ ...asked, limit: PAGE_SIZE, cursor: pageParam || undefined }, { signal }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    // The old list stays on screen while a new search loads.
    placeholderData: keepPreviousData,
  });
}

function errorText(error: unknown): string {
  return error instanceof ApiError && error.code === "rate_limited"
    ? "Too many searches at once. Wait a minute, then try again."
    : "Jobs could not be loaded.";
}

type JobResultsProps = {
  filters: JobFilters;
  /** Only jobs first seen after the last visit. */
  onlyNew: boolean;
  /** Jobs first seen after this time get a "New" mark; null = none; undefined = visit not answered yet. */
  newSince: string | null | undefined;
  view: "list" | "cards" | "table";
  selected: string | null;
  jobHref: (id: string) => string;
  onPick: () => void;
  onClear: () => void;
  /** Stop hiding jobs below the minimum pay. */
  onShowBelow: () => void;
  /** The person's floors (lowest pay per tax term), for the deal sheet. */
  floors?: { amount: string; period: string; tax_term: string }[];
  /** Compact rows in the table view. */
  compact?: boolean;
  /** On a phone, the folded extras; they share the count's line. */
  more?: ReactNode;
};

export function JobResults({
  filters,
  onlyNew,
  newSince,
  view,
  selected,
  jobHref,
  onPick,
  onClear,
  onShowBelow,
  floors = [],
  compact = false,
  more,
}: JobResultsProps) {
  const pages = useJobPages(filters, onlyNew, newSince !== undefined);
  // Rows picked in the table, for the bulk bar; they stay while the person pages on.
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [now] = useState(() => new Date());
  // The job whose deal sheet is open in the table view; Esc closes it.
  const [current, setCurrent] = useState<string | null>(null);
  useEffect(() => {
    if (!current) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setCurrent(null);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [current]);
  const since = newSince ? Date.parse(newSince) : null;
  const isNew = (job: { first_seen_at: string }) =>
    since !== null && Date.parse(job.first_seen_at) > since;

  // The folded extras stay reachable while loading, on errors and with no jobs.
  if (pages.isPending)
    return (
      <>
        {more}
        <Skeleton />
      </>
    );
  if (isForbidden(pages.error))
    return (
      <>
        {more}
        <NoAccess />
      </>
    );
  if (pages.isError) {
    return (
      <>
        {more}
        <div role="alert" className="flex flex-col items-start gap-2 py-6">
          <p>{errorText(pages.error)}</p>
          <SecondaryButton onClick={() => void pages.refetch()}>Try again</SecondaryButton>
        </div>
      </>
    );
  }

  const jobs = pages.data.pages.flatMap((page) => page.items);
  const currentJob = jobs.find((job) => job.id === current);
  const total = pages.data.pages[0]?.approx_total ?? 0;
  const hidden = pages.data.pages[0]?.hidden_below_floor ?? 0;
  // Only stated pay below the floor hides a job; "pay not stated" jobs are never counted here.
  const hiddenLine = hidden > 0 && filters.min_rate && (
    <p className="text-small text-muted">
      {/* 1,000 matches is the cap: the count then covers only the newest 1,000, a lower bound. */}
      Hiding {total >= 1000 ? "at least " : ""}
      {hidden} {hidden === 1 ? "job" : "jobs"} below{" "}
      {rateText(filters.min_rate, filters.min_rate_unit)} ·{" "}
      <button type="button" onClick={onShowBelow} className="font-medium text-primary underline">
        Show them
      </button>
    </p>
  );
  if (jobs.length === 0) {
    return (
      <>
        {more}
        {hasFilters(filters) ? (
          <div className="flex flex-col items-start gap-2 py-6">
            <output>No jobs match. Try removing a filter.</output>
            {hiddenLine}
            <SecondaryButton onClick={onClear}>Clear filters</SecondaryButton>
          </div>
        ) : (
          <output className="block py-6">Search for a job title or skill.</output>
        )}
      </>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-3">
        <output className="block text-small text-muted">
          About {total} {total === 1 ? "job" : "jobs"}
        </output>
        {more}
      </div>
      {hiddenLine}
      {view === "table" ? (
        <>
          <BulkBar picked={[...picked]} onClear={() => setPicked(new Set())} />
          <div className={current ? "grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]" : ""}>
            <JobsTable
              jobs={jobs}
              selected={picked}
              onSelect={(id, on) =>
                setPicked((before) => {
                  const next = new Set(before);
                  if (on) next.add(id);
                  else next.delete(id);
                  return next;
                })
              }
              now={now}
              current={current}
              onOpen={setCurrent}
              compact={compact}
            />
            {currentJob && (
              <DealSheet
                job={currentJob}
                floors={floors}
                now={now}
                onClose={() => setCurrent(null)}
              />
            )}
          </div>
        </>
      ) : view === "cards" ? (
        <>
          <ProfileBanner jobs={jobs} />
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {jobs.map((job) => (
              <div key={job.id} data-list-item={job.id} className="relative flex flex-col">
                <JobCard
                  job={job}
                  detailsHref={jobHref(job.id)}
                  isNew={isNew(job)}
                  floors={floors}
                  compact={compact}
                />
                <CompareToggle id={job.id} title={job.title} corner />
              </div>
            ))}
          </div>
        </>
      ) : (
        <ul aria-label="Jobs" className="flex flex-col gap-2 md:gap-1">
          {jobs.map((job) => (
            <li key={job.id} data-list-item={job.id}>
              <JobRow
                job={job}
                href={jobHref(job.id)}
                selected={job.id === selected}
                onPick={onPick}
                isNew={isNew(job)}
                actions={
                  <>
                    <PassButton job={job} />
                    <CompareToggle id={job.id} title={job.title} />
                  </>
                }
              />
            </li>
          ))}
        </ul>
      )}
      {pages.hasNextPage && (
        <SecondaryButton busy={pages.isFetchingNextPage} onClick={() => void pages.fetchNextPage()}>
          {pages.isFetchingNextPage ? "Loading more jobs…" : "Show more jobs"}
        </SecondaryButton>
      )}
    </div>
  );
}

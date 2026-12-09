import { ApiError, getSearchJobsQueryKey, searchJobs } from "@careeros/api-client";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { CompareToggle } from "./compare-picker";
import { type JobFilters, hasFilters } from "./filters";
import { JobCard } from "./job-card";
import { JobRow } from "./job-row";
import { Skeleton } from "./skeleton";

const PAGE_SIZE = 25;

// orval makes no infinite-query hook for this API, so the generated searchJobs and its key are used here.
function useJobPages(filters: JobFilters) {
  return useInfiniteQuery({
    queryKey: [...getSearchJobsQueryKey(filters), "pages"],
    queryFn: ({ pageParam, signal }) =>
      searchJobs({ ...filters, limit: PAGE_SIZE, cursor: pageParam || undefined }, { signal }),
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
  view: "list" | "cards";
  selected: string | null;
  jobHref: (id: string) => string;
  onPick: () => void;
  onClear: () => void;
};

export function JobResults({ filters, view, selected, jobHref, onPick, onClear }: JobResultsProps) {
  const pages = useJobPages(filters);

  if (pages.isPending) return <Skeleton />;
  if (isForbidden(pages.error)) return <NoAccess />;
  if (pages.isError) {
    return (
      <div role="alert" className="flex flex-col items-start gap-2 py-6">
        <p>{errorText(pages.error)}</p>
        <SecondaryButton onClick={() => void pages.refetch()}>Try again</SecondaryButton>
      </div>
    );
  }

  const jobs = pages.data.pages.flatMap((page) => page.items);
  const total = pages.data.pages[0]?.approx_total ?? 0;
  if (jobs.length === 0) {
    return hasFilters(filters) ? (
      <div className="flex flex-col items-start gap-2 py-6">
        <output>No jobs match. Try removing a filter.</output>
        <SecondaryButton onClick={onClear}>Clear filters</SecondaryButton>
      </div>
    ) : (
      <output className="block py-6">Search for a job title or skill.</output>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <output className="block text-small text-muted">
        About {total} {total === 1 ? "job" : "jobs"}
      </output>
      {view === "cards" ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {jobs.map((job) => (
            <div key={job.id} data-list-item={job.id} className="flex flex-col gap-1">
              <JobCard job={job} detailsHref={jobHref(job.id)} />
              <CompareToggle id={job.id} title={job.title} />
            </div>
          ))}
        </div>
      ) : (
        <ul aria-label="Jobs" className="flex flex-col gap-2">
          {jobs.map((job) => (
            <li key={job.id} data-list-item={job.id} className="flex flex-col gap-1">
              <JobRow
                job={job}
                href={jobHref(job.id)}
                selected={job.id === selected}
                onPick={onPick}
              />
              <CompareToggle id={job.id} title={job.title} />
            </li>
          ))}
        </ul>
      )}
      {pages.hasNextPage && (
        <SecondaryButton
          disabled={pages.isFetchingNextPage}
          onClick={() => void pages.fetchNextPage()}
        >
          {pages.isFetchingNextPage ? "Loading more jobs…" : "Show more jobs"}
        </SecondaryButton>
      )}
    </div>
  );
}

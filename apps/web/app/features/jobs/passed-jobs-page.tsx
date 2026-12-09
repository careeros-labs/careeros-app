import { getListPassedJobsQueryKey, listPassedJobs } from "@careeros/api-client";
import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";
import { JobRow } from "./job-row";
import { PassButton } from "./pass-button";
import { Skeleton } from "./skeleton";

// Same shape as job-results.tsx:useJobPages (orval makes no infinite-query hook).
function usePassedPages() {
  return useInfiniteQuery({
    queryKey: [...getListPassedJobsQueryKey(), "pages"],
    queryFn: ({ pageParam, signal }) =>
      listPassedJobs({ limit: 25, cursor: pageParam || undefined }, { signal }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function PassedJobsPage() {
  const pages = usePassedPages();
  let body;
  if (pages.isPending) body = <Skeleton />;
  else if (pages.isError) {
    body = (
      <LoadError what="Passed jobs" error={pages.error} onRetry={() => void pages.refetch()} />
    );
  } else {
    const jobs = pages.data.pages.flatMap((page) => page.items);
    body =
      jobs.length === 0 ? (
        <p className="text-muted">
          You have not passed on any job. Press Pass on a job that is not for you.
        </p>
      ) : (
        <>
          <ul aria-label="Passed jobs" className="flex flex-col gap-2">
            {jobs.map((job) => (
              <li key={job.id} className="flex flex-wrap items-center gap-3">
                <div className="min-w-0 flex-1">
                  <JobRow job={job} href={`/jobs/${job.id}`} selected={false} onPick={() => {}} />
                </div>
                <PassButton job={job} />
              </li>
            ))}
          </ul>
          {pages.hasNextPage && (
            <SecondaryButton
              disabled={pages.isFetchingNextPage}
              onClick={() => void pages.fetchNextPage()}
            >
              {pages.isFetchingNextPage ? "Loading more jobs…" : "Show more jobs"}
            </SecondaryButton>
          )}
        </>
      );
  }
  return (
    <>
      <PageHeader
        title="Passed jobs"
        purpose="Jobs you said are not for you. Search and Today hide them until you undo."
      />
      <div className="flex max-w-3xl flex-col gap-3">
        <Link to="/jobs" className="font-medium text-primary underline">
          Back to jobs
        </Link>
        {body}
      </div>
    </>
  );
}

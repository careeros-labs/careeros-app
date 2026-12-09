import { useSearchJobs } from "@careeros/api-client";

import { JobCard } from "./job-card";
import { Skeleton } from "./skeleton";

const SHOWN = 3;

/** The 3 best-fitting jobs right after onboarding, as cards. */
export function FirstMatches() {
  const search = useSearchJobs({ limit: 25 });
  let body;
  if (search.isPending) body = <Skeleton />;
  else if (search.isError) {
    body = (
      <p role="alert">
        Your matches could not be loaded.{" "}
        <button
          type="button"
          onClick={() => void search.refetch()}
          className="font-medium underline"
        >
          Try again
        </button>
      </p>
    );
  } else {
    const best = [...search.data.items]
      .sort((a, b) => (b.fit?.score ?? -1) - (a.fit?.score ?? -1))
      .slice(0, SHOWN);
    body =
      best.length === 0 ? (
        <p className="text-muted">No jobs yet. New jobs arrive through the day.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {best.map((job) => (
            <JobCard key={job.id} job={job} detailsHref={`/jobs/${job.id}`} />
          ))}
        </div>
      );
  }
  return (
    <section aria-label="Your first matches" className="flex flex-col gap-3">
      {body}
    </section>
  );
}

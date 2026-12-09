import { useGetMe, useGetToday } from "@careeros/api-client";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { JobRow } from "./job-row";
import { PassButton } from "./pass-button";
import { SaveButton } from "./save-button";
import { Skeleton } from "./skeleton";

// The API picks and ranks these: strong fits first seen in the last day, at most 5.
function useTodayJobs() {
  const flags = useGetMe().data?.flags;
  const today = useGetToday({ query: { enabled: flags?.jobs === true } });
  const off = flags !== undefined && !flags.jobs;
  return { off, today, best: today.data?.new_matches ?? [] };
}

export function useTodayJobsStatus(): BlockStatus {
  const { off, today, best } = useTodayJobs();
  return off ? "empty" : blockStatus(today, best.length);
}

export function TodayJobs() {
  const { off, today, best } = useTodayJobs();
  if (off) return null;
  let body;
  if (today.isPending) body = <Skeleton />;
  else if (today.isError) {
    body = <LoadError what="New jobs" error={today.error} onRetry={() => void today.refetch()} />;
  } else if (best.length === 0) {
    body = <p className="text-muted">No new jobs that fit you well since yesterday.</p>;
  } else {
    body = (
      <ul aria-label="New jobs" className="flex flex-col gap-2">
        {best.map((job) => (
          <li key={job.id} className="flex flex-wrap items-center gap-3">
            <div className="min-w-0 flex-1">
              <JobRow job={job} href={`/jobs/${job.id}`} selected={false} onPick={() => {}} />
            </div>
            <SaveButton job={job} />
            <PassButton job={job} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="today-jobs-heading" className="flex flex-col gap-3">
      <h2 id="today-jobs-heading" className="text-h2 font-semibold">
        Best new jobs for you
      </h2>
      {body}
    </section>
  );
}

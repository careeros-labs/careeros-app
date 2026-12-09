import { useGetMe, useSearchJobs } from "@careeros/api-client";

import type { BlockStatus } from "../../lib/block-status";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { PreferencesHint } from "./job-facts";
import { JobRow } from "./job-row";
import { SaveButton } from "./save-button";
import { Skeleton } from "./skeleton";

const GOOD_FIT = new Set(["excellent", "good"]);
const TOP = 5;

// shortcut: the best 5 of the newest 25 from the last 3 days; a server-side fit sort can replace this later.
function useTodayJobs() {
  const flags = useGetMe().data?.flags;
  const search = useSearchJobs(
    { posted_within: 3, limit: 25 },
    { query: { enabled: flags?.jobs === true } },
  );
  const off = flags !== undefined && !flags.jobs;
  const items = search.data?.items ?? [];
  const best = items
    .filter((job) => job.fit && GOOD_FIT.has(job.fit.label))
    .sort((a, b) => (b.fit?.score ?? 0) - (a.fit?.score ?? 0))
    .slice(0, TOP);
  const noFit = items.length > 0 && items.every((job) => job.fit === null);
  return { off, search, best, noFit };
}

export function useTodayJobsStatus(): BlockStatus {
  const { off, search, best, noFit } = useTodayJobs();
  if (off) return "empty";
  if (search.isPending) return "loading";
  if (search.isError) return "error";
  return best.length > 0 || noFit ? "ready" : "empty";
}

export function TodayJobs() {
  const { off, search, best, noFit } = useTodayJobs();
  if (off) return null;
  let body;
  if (search.isPending) body = <Skeleton />;
  else if (isForbidden(search.error)) body = <NoAccess />;
  else if (search.isError) {
    body = (
      <p role="alert">
        New jobs could not be loaded.{" "}
        <button
          type="button"
          onClick={() => void search.refetch()}
          className="font-medium underline"
        >
          Try again
        </button>
      </p>
    );
  } else if (noFit) body = <PreferencesHint />;
  else if (best.length === 0) {
    body = <p className="text-muted">No new jobs that fit you well in the last 3 days.</p>;
  } else {
    body = (
      <ul aria-label="New jobs" className="flex flex-col gap-2">
        {best.map((job) => (
          <li key={job.id} className="flex flex-wrap items-center gap-3">
            <div className="min-w-0 flex-1">
              <JobRow job={job} href={`/jobs/${job.id}`} selected={false} onPick={() => {}} />
            </div>
            <SaveButton job={job} />
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="today-jobs-heading" className="flex flex-col gap-3">
      <h2 id="today-jobs-heading" className="text-h2 font-semibold">
        New jobs that fit you
      </h2>
      {body}
    </section>
  );
}

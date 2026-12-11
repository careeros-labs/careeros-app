import { useGetMe, useGetToday, useGetTodayDifferent } from "@careeros/api-client";
import { useState } from "react";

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

// shortcut: the "something different" switch is kept on this device only; move it to the profile
// when other screens need it.
const OFF_KEY = "careeros.something-different-off";

function useSwitch(): [boolean, (off: boolean) => void] {
  const [off, setOff] = useState(() => {
    try {
      return localStorage.getItem(OFF_KEY) === "1";
    } catch {
      return false;
    }
  });
  return [
    off,
    (next) => {
      setOff(next);
      try {
        if (next) localStorage.setItem(OFF_KEY, "1");
        else localStorage.removeItem(OFF_KEY);
      } catch {
        // Private window: the switch lasts until the page is closed.
      }
    },
  ];
}

export function useTodayJobsStatus(): BlockStatus {
  const { off, today, best } = useTodayJobs();
  return off ? "empty" : blockStatus(today, best.length);
}

export function TodayJobs() {
  const { off, today, best } = useTodayJobs();
  const [noDifferent, setNoDifferent] = useSwitch();
  // Asking for it counts as showing it, so only ask once the strong list is here and the switch is on.
  const different = useGetTodayDifferent({
    query: { enabled: !off && today.isSuccess && !noDifferent },
  });
  if (off) return null;
  const slot = noDifferent ? null : (different.data ?? null);
  const shown = best.map((job) => ({ job, other: false }));
  if (slot) shown.splice(slot.position - 1, 0, { job: slot.job, other: true });
  let body;
  if (today.isPending) body = <Skeleton />;
  else if (today.isError) {
    body = <LoadError what="New jobs" error={today.error} onRetry={() => void today.refetch()} />;
  } else if (shown.length === 0) {
    body = <p className="text-muted">No new jobs that fit you well since yesterday.</p>;
  } else {
    body = (
      <ul aria-label="New jobs" className="flex flex-col gap-2">
        {shown.map(({ job, other }) => (
          <li key={job.id} className="flex flex-wrap items-center gap-3">
            {other && (
              <p className="basis-full text-small font-medium">
                Something different: not a strong fit, shown on purpose so CareerOS learns what you
                like.
              </p>
            )}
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
      <button
        type="button"
        onClick={() => setNoDifferent(!noDifferent)}
        className="self-start text-small font-medium underline"
      >
        {noDifferent ? "Show one different job again" : "Stop showing a different job"}
      </button>
    </section>
  );
}

import { useGetMe, useGetToday } from "@careeros/api-client";
import { Link } from "react-router";

import { type BlockStatus, blockStatus } from "../../lib/block-status";
import { LoadError } from "../../lib/load-error";
import { STAGE_LABELS } from "../../lib/stages";

/** The Today answer, asked only when Applications is turned on for the account. */
export function useTrackerToday() {
  const flags = useGetMe().data?.flags;
  const today = useGetToday({ query: { enabled: flags?.tracker === true } });
  return { off: flags !== undefined && !flags.tracker, today };
}

function plural(n: number, one: string, many: string) {
  return `${n} ${n === 1 ? one : many}`;
}

function useWaiting() {
  const { off, today } = useTrackerToday();
  const waiting = [...(today.data?.follow_ups_due ?? []), ...(today.data?.saved_not_applied ?? [])];
  return { off, today, waiting };
}

export function useWaitingStatus(): BlockStatus {
  const { off, today, waiting } = useWaiting();
  const ghosted = today.data?.counts.maybe_ghosted ?? 0;
  return off ? "empty" : blockStatus(today, waiting.length + ghosted);
}

export function WaitingApplications() {
  const { off, today, waiting } = useWaiting();
  if (off) return null;
  const ghosted = today.data?.counts.maybe_ghosted ?? 0;
  let body;
  if (today.isPending) body = <p className="text-muted">Loading your applications…</p>;
  else if (today.isError) {
    body = (
      <LoadError
        what="Your applications"
        error={today.error}
        onRetry={() => void today.refetch()}
      />
    );
  } else if (waiting.length === 0) {
    body = <p className="text-muted">Nothing is waiting on you.</p>;
  } else {
    // The API's counts are the totals before each list's cap, so they are the exact numbers.
    const counts = today.data?.counts;
    const total = (counts?.follow_ups_due ?? 0) + (counts?.saved_not_applied ?? 0);
    body = (
      <>
        <p className="text-muted">
          {/* A zero is left out: it would send people looking for something that is not there. */}
          {[
            counts?.follow_ups_due
              ? plural(counts.follow_ups_due, "follow-up due", "follow-ups due")
              : null,
            counts?.saved_not_applied
              ? `${plural(counts.saved_not_applied, "saved job", "saved jobs")} not applied to`
              : null,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {total > waiting.length && (
          <p className="text-small text-muted">
            Showing {waiting.length} of {total}. All of them are in Applications.
          </p>
        )}
        <ul className="flex flex-col gap-2">
          {waiting.map((application) => (
            <li
              key={application.id}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl border border-line bg-surface p-4"
            >
              <Link to={`/jobs/${application.job_id}`} dir="auto" className="font-medium underline">
                {application.job_title}
              </Link>
              <bdi className="text-small text-muted">{application.company_name}</bdi>
              <span className="text-small text-muted">{STAGE_LABELS[application.stage]}</span>
              <p className="basis-full font-medium">{application.next_step}</p>
            </li>
          ))}
        </ul>
      </>
    );
  }
  return (
    <section aria-labelledby="waiting-heading" className="flex flex-col gap-3">
      <h2 id="waiting-heading" className="text-h2 font-semibold">
        Waiting on you
      </h2>
      {body}
      {ghosted > 0 && (
        // Counted by the same follow-ups rule as the "Maybe ghosted" items on Applications.
        <Link to="/applications#follow-ups-heading" className="font-medium text-primary underline">
          {ghosted === 1
            ? "1 application looks ghosted — review"
            : `${ghosted} applications look ghosted — review`}
        </Link>
      )}
      <Link to="/applications" className="text-small text-primary underline">
        All applications
      </Link>
    </section>
  );
}

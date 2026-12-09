import { type InterviewOut, useListInterviews } from "@careeros/api-client";
import { Link } from "react-router";

import { WORKPLACE_LABELS } from "../../lib/job-labels";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { RoundSummary } from "./round-summary";

/** One round with its job: title, company and workplace, then the round itself. */
export function InterviewCard({ interview }: { interview: InterviewOut }) {
  const { job } = interview;
  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-4">
      <p className="flex flex-wrap items-baseline gap-x-3">
        <Link to={`/jobs/${job.id}`} dir="auto" className="font-medium underline">
          {job.title}
        </Link>
        <bdi className="text-small text-muted">{job.company_name ?? "Company not stated"}</bdi>
        {job.workplace && (
          <span className="text-small text-muted">{WORKPLACE_LABELS[job.workplace]}</span>
        )}
      </p>
      <RoundSummary round={interview} job={job} />
    </div>
  );
}

function InterviewList({ items }: { items: InterviewOut[] }) {
  return (
    <ul className="flex flex-col gap-3">
      {items.map((interview) => (
        <li key={interview.id}>
          <InterviewCard interview={interview} />
        </li>
      ))}
    </ul>
  );
}

/** Applications ?tab=interviews: rounds still to come (soonest first), then Earlier. */
export function InterviewsTab() {
  const upcoming = useListInterviews({ upcoming: true });
  const earlier = useListInterviews({ upcoming: false });

  let body;
  if (upcoming.isPending) {
    body = (
      <div
        aria-hidden="true"
        className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  } else if (isForbidden(upcoming.error)) body = <NoAccess />;
  else if (upcoming.isError) {
    body = (
      <p role="alert">
        Interviews could not be loaded.{" "}
        <button type="button" onClick={() => void upcoming.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (upcoming.data.items.length === 0) {
    body = <p>No interviews coming up. Add a round from an application's Rounds button.</p>;
  } else body = <InterviewList items={upcoming.data.items} />;

  return (
    <div className="flex flex-col gap-8">
      <section aria-label="Upcoming interviews">{body}</section>
      {earlier.data && earlier.data.items.length > 0 && (
        <section aria-labelledby="earlier-heading" className="flex flex-col gap-3">
          <h2 id="earlier-heading" className="text-h2 font-semibold">
            Earlier
          </h2>
          <InterviewList items={earlier.data.items} />
        </section>
      )}
    </div>
  );
}

import { Link, useParams, useSearchParams } from "react-router";

import { JobDetail } from "./job-detail";

/** One job as its own page: on a phone, and from a card's Details. The list's filters come back on Back. */
export function JobPage() {
  const { jobId = "" } = useParams();
  const [url] = useSearchParams();
  const query = url.toString();
  const listHref = `/jobs${query ? `?${query}` : ""}`;
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <title>Job details · CareerOS</title>
      <h1 className="sr-only">Job details</h1>
      <Link to={listHref} className="text-primary underline">
        ← All jobs
      </Link>
      <JobDetail jobId={jobId} listHref={listHref} />
    </div>
  );
}

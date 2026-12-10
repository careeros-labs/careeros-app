import { useGetBridgeWork } from "@careeros/api-client";
import { useId } from "react";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { CompanyLine } from "../jobs/job-facts";

/** L6: short paid work while you look, only jobs that pass every one of your own choices. */
export function BridgeWork() {
  const id = useId();
  const bridge = useGetBridgeWork();

  let body;
  if (bridge.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (bridge.isError) {
    body = (
      <LoadError what="Bridge work" error={bridge.error} onRetry={() => void bridge.refetch()} />
    );
  } else {
    const data = bridge.data;
    body = (
      <>
        {data.items.length > 0 ? (
          <ul className="flex flex-col gap-3">
            {data.items.map(({ job, why }) => (
              <li key={job.id} className="flex flex-col gap-1">
                <span className="flex flex-wrap gap-x-2">
                  <Link to={`/jobs/${job.id}`} dir="auto" className="font-medium underline">
                    {job.title}
                  </Link>
                  <span className="text-muted">
                    <CompanyLine job={job} />
                  </span>
                </span>
                <span className="text-small">{why}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>
            {data.legal_reconfirm_due
              ? "Your work status waits for you to tap Still true on Today. Until then nothing shows here."
              : data.work_status_set
                ? "No saved contract, temporary or part-time job passes all your choices right now."
                : "Add your work status in your profile first. CareerOS never guesses it."}
          </p>
        )}
        <p className="text-small text-muted">{data.note}</p>
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Bridge work
      </h2>
      <p className="text-small text-muted">
        Short paid work while you look: contract, temporary or part-time jobs that fit your work
        types, workplace, places, pay and work status, with no warning signs.
      </p>
      {body}
    </section>
  );
}

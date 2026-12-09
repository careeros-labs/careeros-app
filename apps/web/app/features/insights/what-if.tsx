import { useGetWhatIf } from "@careeros/api-client";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";

const jobs = (n: number) => `${n} ${n === 1 ? "job" : "jobs"}`;

/** What one looser preference would add to the good matches; the API scores a copy and saves nothing. */
export function WhatIf() {
  const whatIf = useGetWhatIf();
  let body;
  if (whatIf.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (whatIf.isError) {
    body = <LoadError what="What if" error={whatIf.error} onRetry={() => void whatIf.refetch()} />;
  } else if (whatIf.data.changes.length === 0) {
    body = (
      <p>
        Nothing to widen yet. When your profile limits the workplace, job type, tax term, level or
        pay, this shows what a looser choice would bring.
      </p>
    );
  } else {
    const data = whatIf.data;
    body = (
      <>
        <p>
          {jobs(data.matches)} from the last {data.days} days fit you well now.
        </p>
        <ul className="flex flex-col gap-2">
          {data.changes.map((change) => (
            <li key={change.key}>
              <span className="font-medium">
                {change.text}: {change.more === 0 ? "no more" : `${change.more} more`}
              </span>
              {change.examples.length > 0 && (
                <span className="block text-small text-muted">
                  For example: <bdi>{change.examples.join(", ")}</bdi>
                </span>
              )}
            </li>
          ))}
        </ul>
        <p className="text-small text-muted">
          Nothing changes until you save a new choice in your profile.{" "}
          <Link to="/me" className="font-medium text-primary underline">
            Change your preferences
          </Link>
        </p>
      </>
    );
  }
  return (
    <section aria-labelledby="what-if-heading" className="flex flex-col gap-3">
      <h2 id="what-if-heading" className="text-h2 font-semibold">
        What if you widened your search?
      </h2>
      {body}
    </section>
  );
}

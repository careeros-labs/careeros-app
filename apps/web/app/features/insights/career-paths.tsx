import { useGetCareerPaths } from "@careeros/api-client";
import { useId } from "react";

import { LoadError } from "../../lib/load-error";
import { SafeLink } from "../../lib/safe-link";
import { ScrollBox } from "../../components/scroll-box";

/** L5: backend, data or applied AI, from counts in the person's own stories and tracked jobs. */
export function CareerPaths() {
  const id = useId();
  const career = useGetCareerPaths();

  let body;
  if (career.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (career.isError) {
    body = (
      <LoadError what="Career paths" error={career.error} onRetry={() => void career.refetch()} />
    );
  } else {
    const data = career.data;
    const best = data.paths.find((p) => p.path === data.best);
    body = (
      <>
        <p>
          {best ? (
            <>
              Suggestion: look at <strong>{best.path}</strong> roles first. {best.stories} of your
              confirmed stories and {best.jobs} of your open tracked jobs point there.
            </>
          ) : (
            "No suggestion yet: confirm some stories and track some jobs first."
          )}
        </p>
        <ScrollBox label="Your records by career path">
          <table className="w-full text-left text-small">
            <caption className="sr-only">Your records by career path</caption>
            <thead className="text-muted">
              <tr>
                <th scope="col">Path</th>
                <th scope="col">Your stories</th>
                <th scope="col">Open tracked jobs</th>
              </tr>
            </thead>
            <tbody>
              {data.paths.map((p) => (
                <tr key={p.path}>
                  <th scope="row" className="font-medium">
                    {p.path}
                  </th>
                  <td>{p.stories}</td>
                  <td>{p.jobs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollBox>
        <p className="text-small text-muted">
          A suggestion from counts, not career advice. It knows only your own stories and the jobs
          you track. National pay and growth:{" "}
          {data.sources.map((s, i) => (
            <span key={s.url}>
              {i > 0 && " · "}
              <SafeLink href={s.url}>{s.name}</SafeLink>
            </span>
          ))}
        </p>
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Which path your records point to
      </h2>
      {body}
    </section>
  );
}

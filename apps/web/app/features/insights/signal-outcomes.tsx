import { type Period, useGetSignalOutcomes } from "@careeros/api-client";
import { useId } from "react";

import { LoadError } from "../../lib/load-error";
import { ScrollBox } from "../../components/scroll-box";

/** What followed the applications sent, by each signal their job showed. Read only. */
export function SignalOutcomes({ days }: { days: Period }) {
  const id = useId();
  const outcomes = useGetSignalOutcomes({ days });
  let body;
  if (outcomes.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (outcomes.isError) {
    body = (
      <LoadError what="Signals" error={outcomes.error} onRetry={() => void outcomes.refetch()} />
    );
  } else if (outcomes.data.applications === 0) {
    body = <p>No applications sent in the last {outcomes.data.days} days yet.</p>;
  } else {
    body = (
      <>
        {outcomes.data.signals
          .filter((signal) => signal.groups.length > 0)
          .map((signal) => (
            <ScrollBox key={signal.signal} label={signal.title}>
              <table className="w-full text-left text-small">
                <caption className="text-left font-medium">{signal.title}</caption>
                <thead className="text-muted">
                  <tr>
                    <th scope="col">Shown</th>
                    <th scope="col">Sent</th>
                    <th scope="col">Replies</th>
                    <th scope="col">Interviews</th>
                    <th scope="col">Offers</th>
                  </tr>
                </thead>
                <tbody>
                  {signal.groups.map((group) => (
                    <tr key={group.value}>
                      <th scope="row" className="font-normal">
                        {group.label}
                      </th>
                      <td>{group.sent}</td>
                      <td>{group.reply.text}</td>
                      <td>{group.interview.text}</td>
                      <td>{group.offer.text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollBox>
          ))}
        <p className="text-small text-muted">{outcomes.data.note}</p>
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Do the signals predict anything?
      </h2>
      {body}
    </section>
  );
}

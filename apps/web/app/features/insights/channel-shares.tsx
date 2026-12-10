import {
  getGetChannelSharesQueryKey,
  useApproveChannelPlan,
  useGetChannelShares,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId } from "react";

import { PrimaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { ScrollBox } from "../../components/scroll-box";

/** How the person splits their effort by channel, what each channel answered, and a suggested
 * split that changes nothing until they approve it. */
export function ChannelShares() {
  const id = useId();
  const queryClient = useQueryClient();
  const channels = useGetChannelShares();
  const approve = useApproveChannelPlan({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getGetChannelSharesQueryKey() }),
    },
  });

  let body;
  if (channels.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (channels.isError) {
    body = (
      <LoadError
        what="Your channels"
        error={channels.error}
        onRetry={() => void channels.refetch()}
      />
    );
  } else {
    const data = channels.data;
    const suggestion = data.suggestion;
    body = (
      <>
        <ScrollBox label="Your effort by channel">
          <table className="w-full text-left text-small">
            <caption className="sr-only">Your effort by channel</caption>
            <thead className="text-muted">
              <tr>
                <th scope="col">Channel</th>
                <th scope="col">Your split now</th>
                <th scope="col">Answers ({data.window_days} days)</th>
                {suggestion && <th scope="col">Suggested</th>}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.channel}>
                  <th scope="row" className="font-medium">
                    {row.label}
                  </th>
                  <td>{data.plan.shares[row.channel] ?? 0}%</td>
                  <td>{row.rate.text}</td>
                  {suggestion && <td>{suggestion[row.channel] ?? 0}%</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollBox>
        <ul className="text-small text-muted">
          {data.why.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        {suggestion && (
          <div className="flex flex-wrap items-center gap-3">
            <PrimaryButton
              disabled={approve.isPending}
              onClick={() => approve.mutate({ data: { shares: suggestion } })}
            >
              Approve this split
            </PrimaryButton>
            <p className="text-small text-muted">Nothing changes until you approve it.</p>
          </div>
        )}
        {approve.isError && <p role="alert">The split could not be saved. Try again.</p>}
        {data.history.length > 0 && (
          <details>
            <summary className="cursor-pointer text-small">Earlier splits</summary>
            <ul className="text-small">
              {data.history.map((plan) => (
                <li key={plan.approved_at}>
                  {plan.approved_at?.slice(0, 10)}:{" "}
                  {data.rows.map((r) => `${r.label} ${plan.shares[r.channel] ?? 0}%`).join(", ")}
                </li>
              ))}
            </ul>
          </details>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-h2 font-semibold">
        Where your effort goes
      </h2>
      {body}
    </section>
  );
}
